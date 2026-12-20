package com.zhuoban.pet

import android.content.ContentValues
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.os.Build
import android.os.Environment
import android.os.SystemClock
import android.provider.MediaStore
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.k2fsa.sherpa.onnx.GenerationConfig
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsZipVoiceModelConfig
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Collections
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong
import java.util.zip.ZipInputStream

@CapacitorPlugin(name = "ZipVoice")
class ZipVoicePlugin : Plugin() {
    // 单线程：播放（doSpeak 的播放循环）与导出（doExport）串行执行，不会同时进行（导出前前端会先 stop）
    private val executor = Executors.newSingleThreadExecutor()
    private val generation = AtomicLong(0)
    private val tracks: MutableList<AudioTrack> = Collections.synchronizedList(mutableListOf())
    @Volatile private var engine: OfflineTts? = null
    @Volatile private var engineVoice: String? = null
    @Volatile private var activeCall: PluginCall? = null
    private val prepareLock = Any()
    private var engineBusy = false
    // sherpa 的 Tts 实例不是线程安全的：generateWithConfig 调用本身互斥（旧合成线程可能还在本次 generate 里就被新调用顶掉）
    private val encoderLock = Any()

    // 朗读流水线：合成与播放解耦。executor 负责播放与导出（按序、不等合成）；speak 另起一条合成线程
    // 按序把每个 chunk 预合成好（第 i 段在播第 i-1 段时就已经在合成），回填 recent 缓存供播放线程取用。
    // engine / engineVoice 只由合成线程访问（同一时刻只有一条合成线程，换调用时旧线程按 generation 自行退出）。
    // 缓存（recent）加锁后播放线程、导出线程也可安全读取；导出在同一张锁下写入缓存。
    // engineBusy = 有合成/导出线程正在使用 engine（sherpa 的 Tts 实例不是线程安全的，同一时刻只能有一个使用者）。
    private data class Clip(val startMs: Int, val endMs: Int, val text: String)
    private data class Prompt(val audio: FloatArray, val rate: Int, val text: String)
    private data class Key(val voice: String, val wav: Long, val prompt: String, val speed: Float, val steps: Int, val text: String, val tShift: Float, val guidance: Float)
    private data class Pcm(val samples: FloatArray, val rate: Int)
    private val recentLock = Any()
    private val recent = object : android.util.LruCache<Key, Pcm>(6 * 1024 * 1024) {
        override fun sizeOf(key: Key, value: Pcm) = value.samples.size * 4
    }
    private fun cacheGet(k: Key): Pcm? = synchronized(recentLock) { recent.get(k) }
    private fun cachePut(k: Key, v: Pcm) { if (v.samples.isNotEmpty()) synchronized(recentLock) { recent.put(k, v) } }

    private fun prompt(bytes: ByteArray, crc: Long, text: String, fast: Boolean): Prompt {
        val (audio, rate) = readWav(bytes)
        // Use aligned excerpts only for known bundled recordings. Custom audio stays intact.
        val clip = if (!fast) null else when (crc) {
            1358928066L -> Clip(2090, 4600, "你就得考虑用途和自身的能力了。")
            2756837428L -> Clip(190, 2760, "上坡的时候累很正常。")
            1188000716L -> Clip(4710, 7990, "一句话放在文章里是什么意思，他未必明白。")
            1873858669L -> Clip(1680, 4050, "我没有时间好好陪你玩。")
            728919235L -> Clip(4550, 7960, "那让我照顾你方便点，这里我人生地不熟的。")
            938694666L -> Clip(2050, 4560, "我跟陈哥都熟了，送一趟算什么。")
            1309577631L -> Clip(1800, 3630, "都是些乱七八糟的小事。")
            1056977625L -> Clip(0, 3650, "如果我抓到了，今天宵夜你请，没抓到我请。")
            151098745L -> Clip(0, 3520, "我下楼去取饭的时候碰见他了，就聊了几句。")
            3040284515L -> Clip(1610, 3670, "想必是把自己放心交给你了。")
            else -> null
        }
        if (clip == null) return Prompt(audio, rate, text)
        return Prompt(audio.copyOfRange(clip.startMs * rate / 1000, clip.endMs * rate / 1000), rate, clip.text)
    }

    private fun speechDir() = File(context.filesDir, "speech")
    private fun modelDir() = File(speechDir(), "models/zipvoice")
    private fun voicesDir() = File(speechDir(), "voices")
    private fun localAvatarsDir() = File(context.filesDir, "avatars")

    /**
     * 声线文件解析，支持三种 voice 字符串：
     * - local:<id>          自建角色（files/avatars/<id>/voice.wav|txt）
     * - custom:<avatarId>   内置角色的自定义声线（files/avatars/custom_<avatarId>/voice.wav|txt）
     * - <内置名>            speech/voices/<name>.wav|txt
     */
    private fun voiceFiles(voice: String): Triple<File, File, String>? {
        return when {
            voice.startsWith("local:") -> {
                val dir = File(localAvatarsDir(), voice.substringAfter("local:"))
                Triple(File(dir, "voice.wav"), File(dir, "voice.txt"), voice)
            }
            voice.startsWith("custom:") -> {
                val dir = File(localAvatarsDir(), "custom_" + voice.substringAfter("custom:"))
                Triple(File(dir, "voice.wav"), File(dir, "voice.txt"), voice)
            }
            else -> {
                val w = File(voicesDir(), "$voice.wav")
                val x = File(voicesDir(), "$voice.txt")
                if (w.isFile && x.isFile) Triple(w, x, voice) else null
            }
        }
    }

    /** 从目录里读取录音：非 WAV（mp3/m4a…）先转码回写；读取参考文本，缺省回退默认声线的文本。 */
    private fun loadLocalVoice(dir: File): Triple<FloatArray, Int, String>? {
        val w = File(dir, "voice.wav")
        if (!w.isFile || w.length() < 4000L) return null
        val txtFile = File(dir, "voice.txt")
        var txt = if (txtFile.isFile) txtFile.readText(Charsets.UTF_8).trim() else ""
        if (txt.isEmpty()) {
            val def = File(voicesDir(), "default.txt")
            txt = if (def.isFile) def.readText(Charsets.UTF_8).trim() else ""
        }
        if (txt.isEmpty()) return null
        try {
            val res = AudioWav.convert(w.absolutePath, 12.0)
            val wavBytes = res.wav
            // 若原文件不是 24k 单声道 16-bit PCM，回写标准化后的 WAV，后续朗读直接复用
            if (!(wavBytes.size.toLong() == w.length() && wavBytes.contentEquals(w.readBytes()))) w.writeBytes(wavBytes)
            val (audio, rate) = readWav(wavBytes)
            if (audio.isEmpty()) return null
            return Triple(audio, rate, txt)
        } catch (e: Throwable) {
            return null
        }
    }

    /** 把声线标识解析成实际可用的 voice：已存在则用，否则回退 default。 */
    private fun resolveVoice(voiceRaw: String): String {
        if (voiceRaw.startsWith("local:") || voiceRaw.startsWith("custom:")) {
            val dir = localDirFor(voiceRaw) ?: return "default"
            return if (loadLocalVoice(dir) != null) voiceRaw else "default"
        }
        return if (File(voicesDir(), "$voiceRaw.wav").isFile) voiceRaw else "default"
    }

    private fun localDirFor(voice: String): File? = when {
        voice.startsWith("local:") -> File(localAvatarsDir(), voice.substringAfter("local:"))
        voice.startsWith("custom:") -> File(localAvatarsDir(), "custom_" + voice.substringAfter("custom:"))
        else -> null
    }

    private fun modelReady(): Boolean {
        val d = modelDir()
        return File(d, "encoder.int8.onnx").isFile &&
            File(d, "decoder.int8.onnx").isFile &&
            File(d, "vocos_24khz.onnx").isFile &&
            File(d, "tokens.txt").isFile &&
            File(d, "lexicon.txt").isFile &&
            File(d, "lexicon-en-us.txt").isFile &&
            File(d, "espeak-ng-data").isDirectory
    }

    private fun voicesReady(): Boolean {
        val d = voicesDir()
        if (!File(d, ".voices-v6").exists()) return false
        return listOf("default", "av_zhangqi", "av_xiaozhangqi", "av_xuzhou", "av_yangdajiang", "av_zhaoyong", "av_zhaoyongfei", "av_guopengcheng", "av_wangwanli", "av_yangliu", "av_zhouding", "av_lianghongyuan", "av_liufugang", "av_dongbin", "av_chenshuping", "av_qiancheng", "av_zhaoqiubai", "av_wangyi", "av_linyuanshan", "av_chenhui", "av_laoxie", "av_wanli").all {
            File(d, "$it.wav").length() > 1000 && File(d, "$it.txt").isFile
        }
    }

    @PluginMethod
    fun getStatus(call: PluginCall) {
        val obj = JSObject()
        obj.put("modelReady", modelReady())
        obj.put("voicesReady", voicesReady())
        obj.put("dataReady", modelReady() && voicesReady())
        obj.put("dataDir", speechDir().absolutePath)
        call.resolve(obj)
    }

    @PluginMethod
    fun ensureData(call: PluginCall) {
        executor.execute {
            try {
                synchronized(prepareLock) {
                    copyVoicesFromAssets()
                    if (!modelReady()) extractModelZip()
                }
                val result = JSObject()
                result.put("modelReady", modelReady())
                result.put("voicesReady", voicesReady())
                result.put("dataReady", modelReady() && voicesReady())
                result.put("backend", "CPU")
                call.resolve(result)
            } catch (e: Throwable) {
                call.reject("准备语音数据失败：" + (e.message ?: e.javaClass.simpleName))
            }
        }
    }

    private fun copyVoicesFromAssets() {
        val target = voicesDir()
        target.mkdirs()
        val assets = context.assets
        val marker = File(target, ".voices-v6")
        // Only refresh pairs that still match older built-in recordings and transcripts.
        val previous = mapOf(
            "default_v5" to listOf("add9800e6437f556e096b8fa710050e767006735034f3c23e1818462abbee9da", "c137c9de143cd40d845814e4680032646e00ef131197628f20e1a86fd76029ee"),
            "av_zhangqi_v5" to listOf("cf60edfcaf8e8e1ca5f8dc50f8bba90b96cd14ba2d4b8a6c2aae55c4bd51dd0a", "5d669e61dae366cecd68c24a27f441260d8cee7b3c748873d76fe062987bd283"),
            "av_wangyi" to listOf("3431912153ddd30501a8fdcd655860ddc633c526c6952be2145de24a2bc54019", "503d2808edf886396f88091f0033494de54624a48912134083adb88181583256"),
            "av_qiancheng" to listOf("70788d499646d937bf441d3d29676b3c82862eaf4ed462adb08de6c556cb84fa", "b2e9db501b5d9737c11eed1a2ce533f0da7810a5d00288dc30509ce1a1ccd401"),
            "av_lianghongyuan" to listOf("b607c08aa81d61c1ed4d8bf3e297de8f743fed1a2c3d4f344e76a1cc93c7f7c2", "83e6013f6399405364006c2e27edf913c7edfa4e8496150ea025ef8954066a16"),
            "av_yangdajiang" to listOf("614904c04f24cf3645745c2d83f947df7a89578c8e94a178b346235c6b4a9a4d", "d5596d7624ab37aa59b4938296bc0575a8442f4234d8344d71b0b5d12f313b62"),
            "av_zhangqi" to listOf("089634433cef220f11b060fba347bce57773357069a1ab50f4832bf2c4aeea3c", "b3e67bfcc1309507feab80b98cb235ed245bd2afb87d0d78900beb255b92340a"),
            "av_wanli_v4" to listOf("ebfc5c04597a4675bbe98a290d24db83f6a6b87cb53c627622f8894ddd82d6da", "f53a5de9f01d9111b3057597281f7806b453be2ef127ca9181ecad9758643b8f"),
            "av_qinhuai" to listOf("293d7051e4f66afa44ee5ff482e6e82523ba9ec00b99e0bb38ca79b5c51b773f", "57f956f878c31bce21cd8ee1bdb364f53773e5c96a59ff19e5e5657fca594bb9"),
            "av_liuyi" to listOf("32cb8a01cffa8a49d0ab673a3fb679c1b70096572467efc17ed1eeeabd95fc6c", "618b35354617723ce44cad971c62dae21531bb0db5d6ef243bdfb27cd01a9cb1"),
            "default" to listOf("fb12b4c888d88771bd88c612f35e845816215212ec87ffae89e89ddab2a64abf", "975cb4a58662f27dc9a2631337132e66ba424347cf2820e280212a9153e1700d"),
            "av_wanli" to listOf("1f7b209d8217a6e2c30255ef85a969795abfb4b7ca58abff8cf01804933fd7b0", "0bdae5df3933a893b2bd510f3db6e60208006677e147f0208dcf4cdc131a81bd"),
            "av_laoxie" to listOf("59b2580a57483947d6178b99cbd88d9451d191297d898a99c66de00287d2da5c", "e31045e93abaf4baaa1664951ed3f313ce0f2c3c6d1143da5e0f5cc022946367"),
            "av_chenhui" to listOf("b1936d79357345cfaafa307172902de16fbd16eb5cdcd3814fe807e6d8df3efb", "1bab414e82126e6479da9759428e07cefefb5c0f59cece85b8e72367902549b9"),
            "av_lianghongyuan" to listOf("fa4edebdde997744d2ea09c162cada93914524c5c8de7d40d031ebfa614346bf", "8842cc15e920e8995989e5f455644d20b93fe2e156e315c203fd709dc8222939"),
            "av_liufugang" to listOf("3d11060922d8aefebcd89a746532ef39c406b3f99de61ae670a1ccc7f0125968", "710a2a536f7a3d363c446287ac372d61c26c43cb26461dc4dd6697898441aa7c"),
            "av_chenshuping" to listOf("f58831b3863700ef0ce0651a082a70a44d32f78d6d85357fcccea920938fb6ef", "eba0275127c8808222f1d92878b49cd6a9ce3d62a539be2dcc8d37bce80ffe8a"),
            "av_dongbin" to listOf("c9f8bf99ca2e5707334c2499b4357ec50d8ab7e66fc41e688b30c0e3120cbd26", "3c94aa02a769f7145c4a21c41914eaaafb38e5a4ebf1b2d3a3e92ac04a963891"),
            "av_zhaoyong" to listOf("05af7414ced7de9ca7a2fe55a06a3c76ac10dca74a512ae99150b56b6c07dbad", "21340275862095405341b1ed36c8bdaba8ec2582505ee5ac88e2a996f857885c"),
            "av_zhaoyongfei" to listOf("642485410cef36625eb8a7905d09ab953184dbeee80296362f2c54e3b990411d", "77ef422b05fd0c9310afe0ab8c514b1c03df4d7aa935c9acd147c2925696da1f")
        )
        val refresh = mutableSetOf<String>()
        if (!marker.exists()) {
            for ((id, hashes) in previous) {
                val key = id.removeSuffix("_v4").removeSuffix("_v5")
                val files = listOf("$key.wav", "$key.txt")
                if (files.zip(hashes).all { (name, expected) ->
                    val f = File(target, name)
                    !f.exists() || java.security.MessageDigest.getInstance("SHA-256")
                        .digest(f.readBytes()).joinToString("") { "%02x".format(it) } == expected
                }) refresh.addAll(files)
            }
        }
        val names = assets.list("public/voices") ?: emptyArray()
        for (name in names) {
            if (name.endsWith(".wav") || name.endsWith(".txt")) {
                val dst = File(target, name)
                if (name !in refresh && dst.isFile && dst.length() > (if (name.endsWith(".wav")) 1000L else 0L)) continue
                assets.open("public/voices/$name").use { input ->
                    FileOutputStream(dst).use { out -> input.copyTo(out) }
                }
            }
        }
        marker.createNewFile()
    }

    private fun extractModelZip() {
        val base = speechDir()
        base.mkdirs()
        val marker = File(modelDir(), ".ready")
        if (marker.isFile && modelReady()) return
        val tmp = File(base, "model_extract_tmp")
        if (tmp.exists()) tmp.deleteRecursively()
        tmp.mkdirs()
        context.assets.open("zhuoban_tts/model.zip").use { raw ->
            ZipInputStream(raw).use { zip ->
                val buf = ByteArray(1 shl 16)
                while (true) {
                    val entry = zip.nextEntry ?: break
                    val rel = entry.name.replace('\\', '/').trimStart('/')
                    if (rel.isEmpty() || rel.contains("..")) continue
                    val outFile = File(tmp, rel)
                    if (entry.isDirectory) {
                        outFile.mkdirs()
                    } else {
                        outFile.parentFile?.mkdirs()
                        FileOutputStream(outFile).use { out ->
                            while (true) {
                                val n = zip.read(buf)
                                if (n <= 0) break
                                out.write(buf, 0, n)
                            }
                        }
                    }
                    zip.closeEntry()
                }
            }
        }
        val srcModel = File(tmp, "models/zipvoice")
        if (!srcModel.isDirectory) throw IllegalStateException("模型压缩包内容不完整")
        val dst = modelDir()
        if (dst.exists()) dst.deleteRecursively()
        dst.parentFile?.mkdirs()
        if (!srcModel.renameTo(dst)) {
            srcModel.copyRecursively(dst, overwrite = true)
        }
        tmp.deleteRecursively()
        if (!modelReady()) throw IllegalStateException("模型文件不完整")
        marker.writeText("ok")
    }

    private fun wakeSynth(wake: java.util.concurrent.locks.ReentrantLock) { wake.lock(); try { wake.newCondition().signalAll() } finally { wake.unlock() } }
    private fun awaitNext(wake: java.util.concurrent.locks.ReentrantLock, timeoutMs: Long) { wake.lock(); try { wake.newCondition().await(timeoutMs, java.util.concurrent.TimeUnit.MILLISECONDS) } catch (_: InterruptedException) {} finally { wake.unlock() } }

    /** 等同 ensureEngine，但若另一条线程正在用 engine（旧合成线程还没退出 / 导出进行中），最多等 maxWaitMs 毫秒；
     *  仍忙则返回 null（调用方应放弃本次合成，不要再建第二个引擎抢内存/线程）。 */
    private fun ensureEngineOrNull(numThreads: Int, maxWaitMs: Long): OfflineTts? {
        val deadline = SystemClock.uptimeMillis() + maxWaitMs
        while (true) {
            val tts = synchronized(prepareLock) {
                if (!engineBusy) { engineBusy = true; try { ensureEngine(numThreads) } catch (e: Throwable) { engineBusy = false; throw e } } else null
            }
            if (tts != null) return tts
            if (SystemClock.uptimeMillis() >= deadline) return null
            try { Thread.sleep(25L) } catch (_: InterruptedException) { }
        }
    }

    @Synchronized
    private fun ensureEngine(numThreads: Int): OfflineTts {
        val existing = engine
        if (existing != null) return existing
        val m = modelDir()
        val lexZh = File(m, "lexicon.txt")
        val lexEn = File(m, "lexicon-en-us.txt")
        // sherpa splits on ',' and loads every file: Chinese lexicon + English IPA word list
        val lexiconArg = if (lexEn.isFile) lexZh.absolutePath + "," + lexEn.absolutePath else lexZh.absolutePath
        val zip = OfflineTtsZipVoiceModelConfig(
            tokens = File(m, "tokens.txt").absolutePath,
            encoder = File(m, "encoder.int8.onnx").absolutePath,
            decoder = File(m, "decoder.int8.onnx").absolutePath,
            vocoder = File(m, "vocos_24khz.onnx").absolutePath,
            dataDir = File(m, "espeak-ng-data").absolutePath,
            lexicon = lexiconArg
        )
        val cfg = OfflineTtsConfig(
            model = OfflineTtsModelConfig(
                zipvoice = zip,
                numThreads = numThreads.coerceIn(1, 8),
                debug = false,
                provider = "cpu"
            ),
            maxNumSentences = 1
        )
        val tts = OfflineTts(assetManager = null, config = cfg)
        engine = tts
        return tts
    }

    @PluginMethod
    fun warmUp(call: PluginCall) {
        val threads = (call.getInt("numThreads") ?: 4).coerceIn(1, 8)
        if (!modelReady()) {
            call.resolve(JSObject().put("ready", false))
            return
        }
        executor.execute {
            try {
                ensureEngineOrNull(threads, 3000L) ?: throw IllegalStateException("语音引擎正忙，请稍后再试")
                synchronized(prepareLock) { engineBusy = false }
                call.resolve(JSObject().put("ready", true))
            } catch (e: Throwable) {
                call.reject("模型预热失败：" + (e.message ?: e.javaClass.simpleName))
            }
        }
    }

    @PluginMethod
    fun speak(call: PluginCall) {
        val rawChunks: JSArray? = call.getArray("chunks")
        if (rawChunks == null || rawChunks.length() == 0) {
            call.reject("没有可朗读的文字")
            return
        }
        val voiceRaw = call.getString("voice") ?: "default"
        val voice = resolveVoice(voiceRaw)
        val speed = (call.getDouble("speed") ?: 0.9).toFloat().coerceIn(0.6f, 1.5f)
        val numThreads = (call.getInt("numThreads") ?: 4).coerceIn(1, 8)
        val numSteps = (call.getInt("numSteps") ?: 4).coerceIn(2, 12)
        // Quality tuning validated at 3 steps: t_shift=0.75 + guidance_scale=2.5 improves
        // naturalness/intelligibility over the old defaults without extra decoding steps.
        val tShift = (call.getDouble("tShift") ?: 0.75).toFloat().coerceIn(0.0f, 2.0f)
        val guidance = (call.getDouble("guidanceScale") ?: 2.5).toFloat().coerceIn(0.5f, 5.0f)
        val chunks = ArrayList<Pair<String, Long>>()
        for (i in 0 until rawChunks.length()) {
            val o = rawChunks.optJSONObject(i) ?: continue
            val text = o.optString("text", "").trim()
            if (text.isNotEmpty()) chunks.add(Pair(text, o.optLong("pauseMs", 0L)))
        }
        if (chunks.isEmpty()) {
            call.reject("没有可朗读的文字")
            return
        }
        // 替换当前语音（如回答朗读切到读书）：静默抬起旧调用，不广播 idle，
        // 避免前端把“刚被顶掉”的旧状态当成朗读结束，从而清掉新模式的界面状态。
        cancelActive(true)
        val myGen = generation.incrementAndGet()
        activeCall = call
        val fast = call.getBoolean("fast") == true
        executor.execute { doSpeak(call, myGen, voice, speed, numThreads, numSteps, chunks, fast, tShift, guidance) }
    }

    private fun doSpeak(call: PluginCall, myGen: Long, voice: String, speed: Float, numThreads: Int, numSteps: Int, chunks: List<Pair<String, Long>>, fast: Boolean, tShift: Float, guidance: Float) {
        var started = false
        // 检查点：朗读期间被新调用静默顶掉时，旧调用的 loading/reading 事件可能还在路上。
        // 这里用 generation 与 activeCall 标出当前语音对应的身份，前端据此丢弃过期事件。
        // 不把旧调用的 idle 当成“朗读结束”而清掉状态栏 / 读书界面。
        fun sid(): String = "g$myGen"
        // 合成线程与播放线程之间传递的每一段音频：chunkReady[idx] 就绪后播放线程直接取用。
        val chunkReady = java.util.concurrent.ConcurrentHashMap<Int, Pcm>()
        val chunkFail = java.util.concurrent.atomic.AtomicReference<String?>(null)
        val chunksDone = java.util.concurrent.atomic.AtomicBoolean(false)
        val wake = java.util.concurrent.locks.ReentrantLock()
        var synthThread: Thread? = null
        var claimed = false
        try {
            if (!modelReady() || !voicesReady()) throw IllegalStateException("语音模型还没有准备好，请先点朗读自动准备")
            val localDir = localDirFor(voice)
            val promptOut: Triple<FloatArray, Int, String>
            val crc: Long
            if (localDir != null) {
                val lv = loadLocalVoice(localDir) ?: throw IllegalStateException("克隆声线不可用，请重新上传录音")
                promptOut = lv
                // 克隆声线用 voice.wav 的 CRC 做缓存键：内容变化（重新上传录音）后自动失效
                val wavBytes = File(localDir, "voice.wav").readBytes()
                crc = java.util.zip.CRC32().apply { update(wavBytes) }.value
            } else {
                val voiceFiles = voiceFiles(voice) ?: throw IllegalStateException("当前角色声线文件缺失")
                val refWav = voiceFiles.first
                val refTxt = voiceFiles.second
                if (!refWav.isFile || !refTxt.isFile) throw IllegalStateException("当前角色声线文件缺失")
                val refText = refTxt.readText(Charsets.UTF_8).trim()
                if (refText.isEmpty()) throw IllegalStateException("当前角色声线文字为空")
                val bytes = refWav.readBytes()
                crc = java.util.zip.CRC32().apply { update(bytes) }.value
                val p = prompt(bytes, crc, refText, fast)
                promptOut = Triple(p.audio, p.rate, p.text)
            }
            val (refSamples, refRate, transcript) = promptOut

            notifyState("loading", voice, sid())
            // 旧合成线程（刚被顶掉的调用）可能还在 generateWithConfig 里：等它退出再拿 engine；等不到就放弃这次合成，
            // 避免两个线程并发碰同一个 sherpa Tts 实例，也避免新建第二个引擎。
            val tts = ensureEngineOrNull(numThreads, 3000L + (chunks.size.toLong() * 2500L).coerceAtMost(60000L))
                ?: throw IllegalStateException("语音引擎正忙，请稍后再试")
            claimed = true
            engineVoice = voice
            if (generation.get() != myGen) return

            // 每段各自的合成参数（与导出/缓存键完全一致）
            val genCfgs = chunks.map { (text, pauseMs) ->
                val genCfg = GenerationConfig(
                    silenceScale = 0.2f,
                    speed = speed,
                    sid = 0,
                    referenceAudio = refSamples,
                    referenceSampleRate = refRate,
                    referenceText = transcript,
                    numSteps = numSteps,
                    extra = mapOf("t_shift" to tShift.toString(), "guidance_scale" to guidance.toString())
                )
                Pair(pauseMs.coerceIn(0L, 2500L), genCfg)
            }

            // 合成线程：按序预合成全部 chunk（第 i+1 段在播第 i 段时就已经合成完），不做任何等待播放的 sleep。
            synthThread = Thread(Runnable {
                try {
                    val localTts = tts
                    for ((idx, item) in chunks.withIndex()) {
                        if (generation.get() != myGen) break
                        val text = item.first
                        val genCfg = genCfgs[idx].second
                        val key = Key(voice, crc, transcript, speed, numSteps, text, tShift, guidance)
                        val cached = cacheGet(key)
                        val begin = SystemClock.uptimeMillis()
                        val audio = cached ?: run {
                            val generated = synchronized(encoderLock) { localTts.generateWithConfig(text, genCfg) }
                            val rate = if (generated.sampleRate > 0) generated.sampleRate else 24000
                            val polished = polishSamples(generated.samples, rate)
                            Pcm(polished, rate).also { if (it.samples.isNotEmpty() && generation.get() == myGen) cachePut(key, it) }
                        }
                        android.util.Log.d("ZB-TTS", "part=$idx chars=${text.length} steps=$numSteps ts=$tShift g=$guidance cache=${cached != null} ms=${SystemClock.uptimeMillis()-begin}")
                        if (audio.samples.isEmpty()) throw IllegalStateException("没有生成有效语音，请检查文字或声线")
                        if (generation.get() != myGen) break
                        chunkReady[idx] = audio
                        wakeSynth(wake)
                    }
                } catch (e: Throwable) {
                    // 被新调用顶掉的旧合成线程，报错/中途返回都不该覆盖新调用的结果
                    if (generation.get() == myGen) chunkFail.compareAndSet(null, e.message ?: e.javaClass.simpleName)
                } finally {
                    // 该合成线程不再使用 engine 了：放开引擎给下一个调用
                    synchronized(prepareLock) { engineBusy = false }
                    chunksDone.set(true)
                    wakeSynth(wake)
                }
            }, "zhuoban-tts-synth-$myGen")
            synthThread.start()

            // 播放线程（executor）：按序取 chunkReady[idx]；还没合成好就等待，合成好立刻播，不让播放等整段朗读。
            var nextPlayAt = 0L
            for ((idx, item) in chunks.withIndex()) {
                val pauseMs = genCfgs[idx].first
                val text = item.first
                while (generation.get() == myGen && !chunkReady.containsKey(idx)) {
                    if (chunksDone.get()) break
                    awaitNext(wake, 40L)
                }
                if (generation.get() != myGen) break
                val failMsg = chunkFail.get()
                val audio = chunkReady.remove(idx)
                if (audio == null) {
                    if (failMsg != null) throw IllegalStateException(failMsg)
                    throw IllegalStateException("没有生成有效语音，请检查文字或声线")
                }
                while (SystemClock.uptimeMillis() < nextPlayAt) {
                    if (generation.get() != myGen) break
                    Thread.sleep(minOf(30L, maxOf(1L, nextPlayAt - SystemClock.uptimeMillis())))
                }
                if (generation.get() != myGen) break
                if (!started) { started = true; notifyState("reading", voice, sid()) }
                if (!playChunk(audio.samples, audio.rate, myGen)) return
                if (generation.get() != myGen) return
                // Only advance book progress after AudioTrack has played this chunk.
                val mc = call.getArray("chunkCallbacks")
                if (mc != null && idx < mc.length()) {
                    val cbId = mc.getString(idx)
                    if (!cbId.isNullOrEmpty() && generation.get() == myGen) {
                        val o = JSObject()
                        o.put("index", idx)
                        o.put("id", cbId)
                        o.put("text", text)
                        notifyListeners("chunkDone", o)
                    }
                }
                nextPlayAt = SystemClock.uptimeMillis() + pauseMs
            }
            if (generation.get() != myGen) return
            // 等最后一段播放完
            while (generation.get() == myGen) {
                val remain = nextPlayAt - SystemClock.uptimeMillis()
                if (remain <= 0) break
                Thread.sleep(minOf(30L, remain))
            }
            if (generation.get() == myGen) {
                activeCall = null
                notifyState("idle", voice, sid())
                call.resolve(JSObject().put("ok", true))
            }
        } catch (e: Throwable) {
            if (generation.get() == myGen) {
                activeCall = null
                notifyState("idle", voice, sid())
                call.reject(e.message ?: e.javaClass.simpleName)
            }
        } finally {
            // 不等待旧合成线程：它只读自己的参数、按 generation 退出（可能在 generateWithConfig 里），退出时自己释放 engine。
            // 若合成线程没来得及启动（claim 之后立刻异常），在这里释放。
            if (claimed && synthThread == null) synchronized(prepareLock) { engineBusy = false }
        }
    }

    /**
     * 把整段文字合成为一个 WAV 文件（不播放），用于「导出对话语音」。
     * 参数与 speak 一致：chunks（[{text,pauseMs}]）、voice、speed、numThreads、numSteps、fast、tShift、guidanceScale。
     * 结果先写到 files/speech/exports/<name>.wav，再复制一份到 公共下载目录（Music/桌伴语音 或 Download/桌伴语音），
     * 返回 { path, publicPath, bytes, durationSec, chunks }。
     * 复用与 speak 相同的引擎/参考声线/缓存，不会打断当前正在播放的语音（由前端在导出前先 stop）。
     */
    @PluginMethod
    fun synthesizeToFile(call: PluginCall) {
        val rawChunks: JSArray? = call.getArray("chunks")
        if (rawChunks == null || rawChunks.length() == 0) {
            call.reject("没有可合成的文字")
            return
        }
        val voiceRaw = call.getString("voice") ?: "default"
        val voice = resolveVoice(voiceRaw)
        val speed = (call.getDouble("speed") ?: 0.9).toFloat().coerceIn(0.6f, 1.5f)
        val numThreads = (call.getInt("numThreads") ?: 4).coerceIn(1, 8)
        val numSteps = (call.getInt("numSteps") ?: 4).coerceIn(2, 12)
        val tShift = (call.getDouble("tShift") ?: 0.75).toFloat().coerceIn(0.0f, 2.0f)
        val guidance = (call.getDouble("guidanceScale") ?: 2.5).toFloat().coerceIn(0.5f, 5.0f)
        val fast = call.getBoolean("fast") == true
        val chunks = ArrayList<Pair<String, Long>>()
        for (i in 0 until rawChunks.length()) {
            val o = rawChunks.optJSONObject(i) ?: continue
            val text = o.optString("text", "").trim()
            if (text.isNotEmpty()) chunks.add(Pair(text, o.optLong("pauseMs", 0L)))
        }
        if (chunks.isEmpty()) {
            call.reject("没有可合成的文字")
            return
        }
        var fileName = call.getString("name") ?: "对话语音"
        fileName = fileName.replace(Regex("[\\\\/:*?\"<>|\\r\\n]"), "_").trim()
        if (fileName.isEmpty()) fileName = "对话语音"
        val wantExt = if (fileName.endsWith(".wav", ignoreCase = true)) ".wav" else ".m4a"
        val baseName = fileName.removeSuffix(".m4a").removeSuffix(".wav").removeSuffix(".M4A").removeSuffix(".WAV")
        var outName = (if (baseName.isNotEmpty()) baseName else "对话语音") + wantExt
        if (outName.length > 90) outName = outName.take(90 - 4) + wantExt
        fileName = outName
        // 导出期间不播放：静默顶掉正在进行的朗读（不广播 idle），再用新的 generation 让导出可被 stop 取消。
        // cancelActive 会抬起旧 activeCall，因此顺序必须是：cancelActive → 取 myGen → 再登记 activeCall。
        cancelActive(true)
        val myGen = generation.incrementAndGet()
        activeCall = call
        executor.execute { doExport(call, myGen, voice, speed, numThreads, numSteps, chunks, fast, tShift, guidance, fileName) }
    }

    private fun doExport(call: PluginCall, myGen: Long, voice: String, speed: Float, numThreads: Int, numSteps: Int, chunks: List<Pair<String, Long>>, fast: Boolean, tShift: Float, guidance: Float, fileName: String) {
        var exportClaimed = false
        try {
            if (generation.get() != myGen) { activeCall = null; call.reject("已取消导出"); return }
            if (!modelReady() || !voicesReady()) throw IllegalStateException("语音模型还没有准备好，请先点一次朗读自动准备")
            val localDir = localDirFor(voice)
            val promptOut: Triple<FloatArray, Int, String>
            val crc: Long
            if (localDir != null) {
                val lv = loadLocalVoice(localDir) ?: throw IllegalStateException("克隆声线不可用，请重新上传录音")
                promptOut = lv
                val wavBytes = File(localDir, "voice.wav").readBytes()
                crc = java.util.zip.CRC32().apply { update(wavBytes) }.value
            } else {
                val voiceFiles = voiceFiles(voice) ?: throw IllegalStateException("当前角色声线文件缺失")
                val refWav = voiceFiles.first
                val refTxt = voiceFiles.second
                if (!refWav.isFile || !refTxt.isFile) throw IllegalStateException("当前角色声线文件缺失")
                val refText = refTxt.readText(Charsets.UTF_8).trim()
                if (refText.isEmpty()) throw IllegalStateException("当前角色声线文字为空")
                val bytes = refWav.readBytes()
                crc = java.util.zip.CRC32().apply { update(bytes) }.value
                val p = prompt(bytes, crc, refText, fast)
                promptOut = Triple(p.audio, p.rate, p.text)
            }
            val (refSamples, refRate, transcript) = promptOut
            // 导出与新合成线程互斥：旧合成线程（刚被 speak 顶掉）退出前等一等；等不到就放弃本次导出
            val tts = ensureEngineOrNull(numThreads, 5000L) ?: throw IllegalStateException("语音引擎正忙，请稍后再试")
            exportClaimed = true
            val out = ByteArrayOutputStream()
            var sampleRate = 24000
            var made = 0
            for ((idx, item) in chunks.withIndex()) {
                if (generation.get() != myGen) { activeCall = null; call.reject("已取消导出"); return }
                val text = item.first
                val pauseMs = item.second.coerceIn(0L, 3000L)
                val genCfg = GenerationConfig(
                    silenceScale = 0.2f,
                    speed = speed,
                    sid = 0,
                    referenceAudio = refSamples,
                    referenceSampleRate = refRate,
                    referenceText = transcript,
                    numSteps = numSteps,
                    extra = mapOf("t_shift" to tShift.toString(), "guidance_scale" to guidance.toString())
                )
                val key = Key(voice, crc, transcript, speed, numSteps, text, tShift, guidance)
                val cached = cacheGet(key)
                val begin = SystemClock.uptimeMillis()
                val audio = cached ?: run {
                    val generated = synchronized(encoderLock) { tts.generateWithConfig(text, genCfg) }
                    val rate = if (generated.sampleRate > 0) generated.sampleRate else 24000
                    Pcm(polishSamples(generated.samples, rate), rate).also { cachePut(key, it) }
                }
                android.util.Log.d("ZB-TTS", "export part=$idx chars=${text.length} steps=$numSteps cache=${cached != null} ms=${SystemClock.uptimeMillis()-begin}")
                val samples = audio.samples
                if (samples.isEmpty()) continue
                if (made == 0) sampleRate = audio.rate
                if (audio.rate != sampleRate) {
                    // 不同采样率极少见；按先到的采样率统一
                    val rs = if (audio.rate > sampleRate) downsample(samples, audio.rate, sampleRate) else samples
                    appendPcm16(out, rs)
                } else {
                    appendPcm16(out, samples)
                }
                made++
                // 段间停顿（最后一段不补）
                if (idx < chunks.lastIndex && pauseMs > 0) {
                    val pad = ShortArray((sampleRate * pauseMs / 1000L).toInt().coerceAtLeast(1))
                    val pb = ByteBuffer.allocate(pad.size * 2).order(ByteOrder.LITTLE_ENDIAN)
                    pb.asShortBuffer().put(pad)
                    out.write(pb.array())
                }
            }
            if (generation.get() != myGen) { activeCall = null; call.reject("已取消导出"); return }
            val pcm = out.toByteArray()
            if (pcm.isEmpty()) throw IllegalStateException("没有合成出声音")
            // 导出格式：默认 M4A（AAC-LC + MP4 封装，系统 MediaCodec/MediaMuxer，无额外依赖）；
            // 设备没有 AAC 编码器时自动回退为原来的 16-bit PCM WAV。
            val wantM4a = fileName.lowercase().endsWith(".m4a")
            val m4a = if (wantM4a) encodeM4aOrNull(pcm, sampleRate) else null
            val outBytes: ByteArray
            val finalName: String
            val mime: String
            if (m4a != null) {
                outBytes = m4a
                finalName = fileName
                mime = "audio/mp4"
            } else {
                outBytes = wavHeader(pcm.size, sampleRate, 1) + pcm
                finalName = if (wantM4a) fileName.removeSuffix(".m4a").removeSuffix(".M4A") + ".wav" else fileName
                mime = "audio/wav"
            }
            val dir = File(speechDir(), "exports")
            if (!dir.isDirectory) dir.mkdirs()
            val dst = File(dir, finalName)
            FileOutputStream(dst).use { it.write(outBytes) }
            val publicName = publishToDownloads(outBytes, finalName, mime)
            val obj = JSObject()
            obj.put("path", dst.absolutePath)
            if (publicName != null) obj.put("publicPath", publicName)
            obj.put("bytes", outBytes.size)
            obj.put("format", if (m4a != null) "m4a" else "wav")
            obj.put("durationSec", (pcm.size / 2) / sampleRate.toDouble())
            obj.put("chunks", made)
            obj.put("voice", voice)
            if (generation.get() == myGen) {
                activeCall = null
                call.resolve(obj)
            } else {
                call.reject("已取消导出")
            }
        } catch (e: Throwable) {
            if (generation.get() == myGen) {
                activeCall = null
                call.reject("导出语音失败：" + (e.message ?: e.javaClass.simpleName))
            } else {
                call.reject("已取消导出")
            }
        } finally {
            if (exportClaimed) synchronized(prepareLock) { engineBusy = false }
        }
    }

    private fun appendPcm16(out: ByteArrayOutputStream, samples: FloatArray) {
        val bb = ByteBuffer.allocate(samples.size * 2).order(ByteOrder.LITTLE_ENDIAN)
        for (s in samples) {
            val v = (s.coerceIn(-1f, 1f) * 32767f).toInt().coerceIn(-32768, 32767)
            bb.putShort(v.toShort())
        }
        out.write(bb.array())
    }

    private fun downsample(samples: FloatArray, from: Int, to: Int): FloatArray {
        if (from == to || samples.isEmpty()) return samples
        val outLen = (samples.size.toLong() * to / from).toInt().coerceAtLeast(1)
        val out = FloatArray(outLen)
        val step = from.toDouble() / to
        var pos = 0.0
        for (i in 0 until outLen) {
            val i0 = pos.toInt()
            val f = (pos - i0).toFloat()
            val s0 = samples[minOf(i0, samples.size - 1)]
            val s1 = samples[minOf(i0 + 1, samples.size - 1)]
            out[i] = s0 * (1 - f) + s1 * f
            pos += step
        }
        return out
    }

    /**
     * 用系统 MediaCodec（AAC-LC）+ MediaMuxer（MP4）把 16-bit PCM 编成 .m4a 字节。
     * 设备没有 AAC 编码器或编码失败时返回 null（调用方回退 WAV 导出）。
     */
    private fun encodeM4aOrNull(pcm: ByteArray, rateIn: Int): ByteArray? {
        val rate = if (rateIn > 0) rateIn else 24000
        val bitRate = 48000
        var codec: MediaCodec? = null
        var muxer: MediaMuxer? = null
        val tmp = File(context.cacheDir, "zb_export_" + System.nanoTime() + ".m4a")
        try {
            val fmt = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, rate, 1)
            fmt.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
            fmt.setInteger(MediaFormat.KEY_BIT_RATE, bitRate)
            fmt.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16384)
            codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
            codec.configure(fmt, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            codec.start()
            muxer = MediaMuxer(tmp.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            var trackIndex = -1
            var muxerStarted = false
            val info = MediaCodec.BufferInfo()
            var inOff = 0
            var inEos = false
            var outEos = false
            while (!outEos) {
                if (!inEos) {
                    val inIdx = codec.dequeueInputBuffer(10000)
                    if (inIdx >= 0) {
                        val ib = codec.getInputBuffer(inIdx) ?: ByteBuffer.allocate(0)
                        ib.clear()
                        val n = minOf(ib.remaining(), pcm.size - inOff)
                        if (n > 0) {
                            ib.put(pcm, inOff, n)
                            inOff += n
                        }
                        val flags = if (inOff >= pcm.size) {
                            inEos = true
                            MediaCodec.BUFFER_FLAG_END_OF_STREAM
                        } else 0
                        codec.queueInputBuffer(inIdx, 0, if (n > 0) n else 0, 0, flags)
                    }
                }
                val outIdx = codec.dequeueOutputBuffer(info, 10000)
                if (outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    val newFmt = codec.outputFormat
                    if (!muxerStarted) {
                        trackIndex = muxer.addTrack(newFmt)
                        muxer.start()
                        muxerStarted = true
                    }
                } else if (outIdx >= 0) {
                    val ob = codec.getOutputBuffer(outIdx)
                    if (ob != null) {
                        val flags = info.flags
                        val eos = (flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0
                        val cfg = (flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0
                        if (info.size > 0 && !cfg && muxerStarted && trackIndex >= 0) {
                            ob.position(info.offset)
                            ob.limit(info.offset + info.size)
                            muxer.writeSampleData(trackIndex, ob, info)
                        }
                        if (eos) outEos = true
                    }
                    codec.releaseOutputBuffer(outIdx, false)
                }
            }
            if (!muxerStarted) return null
            muxer.stop()
            muxer.release()
            muxer = null
            val bytes = tmp.readBytes()
            if (bytes.size < 16) return null
            return bytes
        } catch (e: Throwable) {
            android.util.Log.w("ZB-TTS", "M4A encode failed, fallback to WAV: " + (e.message ?: e.javaClass.simpleName))
            return null
        } finally {
            try { codec?.stop() } catch (_: Throwable) {}
            try { codec?.release() } catch (_: Throwable) {}
            try { muxer?.release() } catch (_: Throwable) {}
            try { tmp.delete() } catch (_: Throwable) {}
        }
    }

    private fun wavHeader(dataLen: Int, rate: Int, channels: Int): ByteArray {
        val bb = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        bb.put("RIFF".toByteArray(Charsets.US_ASCII))
        bb.putInt(36 + dataLen)
        bb.put("WAVE".toByteArray(Charsets.US_ASCII))
        bb.put("fmt ".toByteArray(Charsets.US_ASCII))
        bb.putInt(16)
        bb.putShort(1)
        bb.putShort(channels.toShort())
        bb.putInt(rate)
        bb.putInt(rate * channels * 2)
        bb.putShort((channels * 2).toShort())
        bb.putShort(16)
        bb.put("data".toByteArray(Charsets.US_ASCII))
        bb.putInt(dataLen)
        return bb.array()
    }

    /**
     * 把 WAV 复制一份到公共目录，方便用户在「文件管理」里找到：
     * - Android 10+：MediaStore.Downloads（下载/桌伴语音）且 KIND_MEDIA 以保证可见；失败回退 Download/桌伴语音/xxx.wav
     * - Android 9-：Environment.DIRECTORY_MUSIC 下 Music/桌伴语音/xxx.wav
     * 返回公共路径字符串；失败返回 null（私有目录里的副本仍在）。
     */
    private fun publishToDownloads(wav: ByteArray, fileName: String, mime: String = "audio/wav"): String? {
        val sub = "桌伴语音"
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                try {
                    val values = ContentValues()
                    values.put(MediaStore.MediaColumns.DISPLAY_NAME, fileName)
                    values.put(MediaStore.MediaColumns.MIME_TYPE, mime)
                    values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_MUSIC + "/" + sub)
                    values.put(MediaStore.MediaColumns.IS_PENDING, 1)
                    val uri = context.contentResolver.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, values)
                    if (uri != null) {
                        context.contentResolver.openOutputStream(uri)?.use { it.write(wav) }
                        context.contentResolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
                        return (Environment.DIRECTORY_MUSIC + "/" + sub + "/" + fileName)
                    }
                } catch (_: Throwable) {}
            }
            val base: File = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC)
            val dir = File(base, sub)
            if (!dir.isDirectory) dir.mkdirs()
            val dst = File(dir, fileName)
            FileOutputStream(dst).use { it.write(wav) }
            return dst.absolutePath
        } catch (e: Throwable) {
            // MediaStore 不可用时回退到 Download 目录
            try {
                val base = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                val dir = File(base, sub)
                if (!dir.isDirectory) dir.mkdirs()
                val dst = File(dir, fileName)
                FileOutputStream(dst).use { it.write(wav) }
                return dst.absolutePath
            } catch (e2: Throwable) {
                return null
            }
        }
    }

    /** Preserve quiet consonants and the full timing; only normalize the loudness. */
    private fun polishSamples(input: FloatArray, sr: Int): FloatArray {
        if (sr <= 0 || input.size < (sr * 0.25f).toInt()) return input
        val arr = input.copyOf()
        val hop = maxOf(1, (sr * 0.005f).toInt())
        val points = (arr.size + hop - 1) / hop
        if (points > 3) {
            val n = arr.size
            val prefix = DoubleArray(n + 1)
            var s = 0.0
            var idx = 0
            while (idx < n) { val x = arr[idx].toDouble(); s += x * x; prefix[idx + 1] = s; idx++ }
            val radius = 3 * hop
            val rms = DoubleArray(points)
            var p = 0
            while (p < points) {
                val c = p * hop
                val lo = maxOf(0, c - radius)
                val hi = minOf(n, c + radius)
                val m = if (hi > lo) (prefix[hi] - prefix[lo]) / (hi - lo) else 0.0
                rms[p] = kotlin.math.sqrt(maxOf(m, 1e-12))
                p++
            }
            val sorted = rms.clone()
            sorted.sort()
            val level = sorted[((points - 1) * 0.9).toInt()]
            var scale = if (level > 0.035) minOf(1.25, 0.159 / level) else 1.0
            var maxAbs = 0.0
            for (v in arr) { val a = kotlin.math.abs(v).toDouble(); if (a > maxAbs) maxAbs = a }
            if (maxAbs > 0.0 && scale > 0.91 / maxAbs) scale = 0.91 / maxAbs
            if (scale != 1.0) {
                val sf = scale.toFloat()
                for (q in arr.indices) arr[q] *= sf
            }
        }
        return arr
    }

    private fun notifyState(state: String, voice: String, sid: String? = null) {
        val data = JSObject()
        data.put("state", state)
        data.put("voice", voice)
        if (sid != null) data.put("sid", sid)
        try { notifyListeners("state", data) } catch (_: Throwable) {}
    }

    private fun playChunk(samples: FloatArray, sampleRate: Int, myGen: Long): Boolean {
        val sr = if (sampleRate > 0) sampleRate else 24000
        val lead = sr / 100
        val tail = sr * 70 / 1000
        val shorts = ShortArray(lead + samples.size + tail)
        samples.forEachIndexed { i, v ->
            shorts[lead + i] = (v.coerceIn(-1f, 1f) * 32767f).toInt().toShort()
        }
        val minBuf = AudioTrack.getMinBufferSize(sr, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT).coerceAtLeast(4096)
        val track = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(sr)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                    .build()
            )
            .setBufferSizeInBytes(maxOf(minBuf, shorts.size * 2))
            .setTransferMode(AudioTrack.MODE_STATIC)
            .build()
        var registered = false
        try {
            val written = track.write(shorts, 0, shorts.size, AudioTrack.WRITE_BLOCKING)
            if (written != shorts.size) throw IllegalStateException("Audio output did not accept the full chunk")
            synchronized(tracks) {
                if (generation.get() != myGen) return false
                tracks.add(track)
                registered = true
                track.play()
            }
            val timeoutAt = SystemClock.uptimeMillis() + shorts.size * 1000L / sr + 5000L
            while (generation.get() == myGen) {
                val head = track.playbackHeadPosition
                if (head >= shorts.size) return true
                if (SystemClock.uptimeMillis() >= timeoutAt) {
                    throw IllegalStateException("Audio playback did not finish; progress was not advanced")
                }
                Thread.sleep(12L)
            }
            return false
        } catch (e: Exception) {
            if (generation.get() != myGen) return false
            throw e
        } finally {
            if (!registered || synchronized(tracks) { tracks.remove(track) }) closeTrack(track)
        }
    }

    private fun closeTrack(track: AudioTrack) {
        try { if (track.playState == AudioTrack.PLAYSTATE_PLAYING) track.stop() } catch (_: Throwable) {}
        try { track.release() } catch (_: Throwable) {}
    }

    private fun stopTracks() {
        val snapshot = synchronized(tracks) { tracks.toList().also { tracks.clear() } }
        for (track in snapshot) closeTrack(track)
    }

    private fun stopInternal(call: PluginCall?) {
        cancelActive(false)
        if (call != null) call.resolve(JSObject().put("stopped", true))
    }

    /** 取消正在进行的朗读：generation 自增让旧协程退出、停掉一切音轨、抬起挂起的调用。
     * silent=true 时不广播 idle（用于立刻接上新一次 speak，状态由新调用接管）。 */
    @Synchronized
    private fun cancelActive(silent: Boolean) {
        val sup = generation.incrementAndGet()
        stopTracks()
        val c = activeCall
        activeCall = null
        if (c != null) {
            try { c.resolve(JSObject().put("stopped", true)) } catch (_: Throwable) {}
            // 带上被取消调用的 sid（g<被顶掉的 generation>）：前端按 sid 丢弃旧调用的事件
            if (!silent) { try { notifyState("idle", engineVoice ?: "default", "g$sup") } catch (_: Throwable) {} }
        }
    }

    @PluginMethod
    fun stop(call: PluginCall) {
        stopInternal(call)
    }

    /**
     * 把用户选的录音转成 24kHz 16-bit 单声道 WAV，存到 files/avatars/<voiceId>/voice.wav，
     * 并写入参考文本 voice.txt。
     * voiceId：自建角色为 local_xxx；内置角色为 custom_<某内置 id>。src 为 LocalAvatar.importAudio 复制好的绝对路径。
     */
    @PluginMethod
    fun prepareVoice(call: PluginCall) {
        val id = call.getString("id") ?: ""
        if (!Regex("^[a-z0-9_]{1,40}$").matches(id)) { call.reject("角色 ID 不合法"); return }
        val src = call.getString("src") ?: ""
        if (src.isEmpty()) { call.reject("缺少录音文件"); return }
        val text = call.getString("text") ?: ""
        val maxSec = call.getDouble("maxSeconds") ?: 12.0
        executor.execute {
            try {
                val dir = File(localAvatarsDir(), id)
                if (!dir.isDirectory) dir.mkdirs()
                val tmpSrc = File(dir, "voice_src.tmp")
                val srcFile = File(src)
                if (!srcFile.isFile) { call.reject("找不到录音文件"); return@execute }
                val result = AudioWav.convert(srcFile.absolutePath, maxSec)
                val wav = File(dir, "voice.wav")
                FileOutputStream(wav).use { it.write(result.wav) }
                val txtFile = File(dir, "voice.txt")
                if (text.trim().isNotEmpty()) txtFile.writeText(text.trim(), Charsets.UTF_8) else if (txtFile.exists()) txtFile.delete()
                // 清理导入的原始文件（voice_src.* 与 voice_src.tmp）
                dir.listFiles()?.forEach { f -> if (f.name.startsWith("voice_src")) f.delete() }
                val obj = JSObject()
                obj.put("durationSec", result.durationSec)
                obj.put("srcSec", result.srcSec)
                obj.put("rms", result.rms)
                obj.put("bytes", wav.length())
                obj.put("hasText", text.trim().isNotEmpty())
                call.resolve(obj)
            } catch (e: Throwable) {
                call.reject("处理录音失败：" + (e.message ?: e.javaClass.simpleName))
            }
        }
    }

    /** 只改参考文本（不重新转码录音）。text 为空时删除 voice.txt，朗读时回退默认参考文本。 */
    @PluginMethod
    fun updateVoiceText(call: PluginCall) {
        val id = call.getString("id") ?: ""
        if (!Regex("^[a-z0-9_]{1,40}$").matches(id)) { call.reject("角色 ID 不合法"); return }
        val text = (call.getString("text") ?: "").trim()
        try {
            val dir = File(localAvatarsDir(), id)
            if (!dir.isDirectory) { call.reject("还没有为该角色设置录音"); return }
            val tf = File(dir, "voice.txt")
            if (text.isEmpty()) { if (tf.exists()) tf.delete() } else tf.writeText(text, Charsets.UTF_8)
            call.resolve(JSObject().put("ok", true).put("hasText", text.isNotEmpty()))
        } catch (e: Throwable) {
            call.reject("保存参考文本失败：" + (e.message ?: e.javaClass.simpleName))
        }
    }

    @PluginMethod
    fun removeVoice(call: PluginCall) {
        val id = call.getString("id") ?: ""
        if (!Regex("^[a-z0-9_]{1,40}$").matches(id)) { call.reject("角色 ID 不合法"); return }
        try {
            val dir = File(localAvatarsDir(), id)
            if (dir.isDirectory) {
                dir.listFiles()?.forEach { f -> if (f.name.startsWith("voice")) f.delete() }
                // 内置角色的自定义声线目录里只有声线文件，空了就删目录
                if (id.startsWith("custom_") && (dir.listFiles()?.isEmpty() ?: true)) dir.delete()
            }
            call.resolve(JSObject().put("removed", true))
        } catch (e: Throwable) {
            call.reject("移除录音失败：" + (e.message ?: e.javaClass.simpleName))
        }
    }

    private fun readWav(bytes: ByteArray): Pair<FloatArray, Int> {
        if (bytes.size < 44 || String(bytes, 0, 4, Charsets.US_ASCII) != "RIFF" || String(bytes, 8, 4, Charsets.US_ASCII) != "WAVE") {
            throw IllegalArgumentException("参考声线不是有效的 WAV 文件")
        }
        var pos = 12
        var format = 1
        var channels = 1
        var sampleRate = 0
        var bits = 16
        var dataStart = -1
        var dataLen = 0
        while (pos + 8 <= bytes.size) {
            val id = String(bytes, pos, 4, Charsets.US_ASCII)
            val size = leInt(bytes, pos + 4)
            val body = pos + 8
            if (id == "fmt " && body + 16 <= bytes.size) {
                format = leShort(bytes, body)
                channels = leShort(bytes, body + 2).coerceAtLeast(1)
                sampleRate = leInt(bytes, body + 4)
                bits = leShort(bytes, body + 14)
            } else if (id == "data") {
                dataStart = body
                dataLen = minOf(size, bytes.size - body)
                break
            }
            if (size < 0) break
            pos = body + size + (size and 1)
        }
        if (format != 1 || bits != 16 || sampleRate <= 0 || dataStart < 0 || dataLen <= 0) {
            throw IllegalArgumentException("参考声线需要 16 位 PCM WAV")
        }
        val frames = dataLen / 2 / channels
        if (frames < sampleRate / 2) throw IllegalArgumentException("参考声线太短")
        val out = FloatArray(frames)
        var off = dataStart
        for (i in 0 until frames) {
            var sum = 0f
            for (c in 0 until channels) {
                val lo = bytes[off].toInt() and 0xff
                val hi = bytes[off + 1].toInt() shl 8
                val s = (hi or lo).toShort().toInt().toFloat() / 32768f
                sum += s
                off += 2
            }
            out[i] = sum / channels
        }
        return Pair(out, sampleRate)
    }

    private fun leShort(b: ByteArray, i: Int): Int {
        return (b[i].toInt() and 0xff) or ((b[i + 1].toInt() and 0xff) shl 8)
    }
    private fun leInt(b: ByteArray, i: Int): Int {
        return (b[i].toInt() and 0xff) or ((b[i + 1].toInt() and 0xff) shl 8) or
            ((b[i + 2].toInt() and 0xff) shl 16) or ((b[i + 3].toInt() and 0xff) shl 24)
    }
}
