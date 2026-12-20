package com.zhuoban.pet;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;

/**
 * 把用户选择的录音（wav / mp3 / m4a / aac / ogg / flac 等系统支持的格式）解码为
 * ZipVoice 需要的参考音：16-bit PCM、单声道、24kHz WAV。
 *
 * - WAV 输入直接解析，不依赖硬件解码器；
 * - 其他格式走 MediaExtractor + MediaCodec（系统自带解码器）；
 * - 输出：去掉头尾静音（保留中间停顿）、按 95 分位归一化音量、超过 maxSeconds 时截取
 *   能量最足的一段，然后重采样到 24kHz。
 */
public final class AudioWav {
    public static final int TARGET_RATE = 24000;

    private AudioWav() {}

    public static final class Result {
        public byte[] wav = new byte[0];
        public double durationSec = 0;
        public double srcSec = 0;
        public int srcRate = 0;
        public double rms = 0;
    }

    public static Result convert(String path, double maxSeconds) throws Exception {
        Raw raw = decode(path);
        if (raw == null || raw.mono == null || raw.mono.length == 0) throw new Exception("没有解码出音频数据");
        if (raw.rate <= 0) throw new Exception("无法识别录音采样率");
        float[] mono = trimSilence(raw.mono, raw.rate);
        double srcSec = mono.length / (double) raw.rate;
        if (mono.length == 0) throw new Exception("录音里没有找到人声");
        if (srcSec < 0.8) throw new Exception("录音太短，至少需要 3 秒以上清晰说话（检测到约 " + String.format(java.util.Locale.ROOT, "%.1f", srcSec) + " 秒）");
        mono = normalize(mono);

        int maxSamples = maxSeconds > 0 ? (int) Math.round(maxSeconds * raw.rate) : 0;
        if (maxSamples > 0 && mono.length > maxSamples) {
            int start = bestWindow(mono, raw.rate, maxSamples);
            float[] cut = new float[maxSamples];
            System.arraycopy(mono, start, cut, 0, maxSamples);
            mono = cut;
        }
        float[] out = raw.rate == TARGET_RATE ? mono : resample(mono, raw.rate, TARGET_RATE);

        Result r = new Result();
        r.wav = toWav(out, TARGET_RATE);
        r.durationSec = out.length / (double) TARGET_RATE;
        r.srcRate = raw.rate;
        r.srcSec = srcSec;
        r.rms = rms(out);
        return r;
    }

    public static final class Raw {
        public float[] mono;
        public int rate;
    }

    /* ---------------- 解码 ---------------- */

    public static Raw decode(String path) throws Exception {
        Raw wav = tryDecodeWav(path);
        if (wav != null) return wav;
        return decodeWithMediaCodec(path);
    }

    /** 纯 Java 解析 RIFF/WAVE（PCM 8/16/24/32-bit、浮点 32/64-bit、常见 ADPCM 不处理）。 */
    private static Raw tryDecodeWav(String path) {
        try {
            java.io.File f = new java.io.File(path);
            if (f.length() < 44 || f.length() > 200L * 1024 * 1024) return null;
            byte[] b = java.nio.file.Files.readAllBytes(f.toPath());
            if (b[0] != 'R' || b[1] != 'I' || b[2] != 'F' || b[3] != 'F' || b[8] != 'W' || b[9] != 'A' || b[10] != 'V' || b[11] != 'E') return null;
            ByteBuffer bb = ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN);
            int pos = 12, format = 1, channels = 1, rate = 0, bits = 16, dataStart = -1, dataLen = 0;
            while (pos + 8 <= b.length) {
                String id = new String(b, pos, 4, StandardCharsets.US_ASCII);
                int size = bb.getInt(pos + 4);
                int body = pos + 8;
                if ("fmt ".equals(id) && body + 16 <= b.length) {
                    format = bb.getShort(body) & 0xffff;
                    channels = Math.max(1, bb.getShort(body + 2) & 0xffff);
                    rate = bb.getInt(body + 4);
                    bits = bb.getShort(body + 14) & 0xffff;
                } else if ("data".equals(id)) {
                    dataStart = body;
                    dataLen = Math.min(size, b.length - body);
                    break;
                }
                if (size < 0) break;
                pos = body + size + (size & 1);
            }
            if (dataStart < 0 || dataLen <= 0 || rate <= 0) return null;
            int bytesPer = bits / 8;
            if (bytesPer <= 0) return null;
            boolean isFloat = format == 3;
            if (!(format == 1 || isFloat)) return null;
            int frameBytes = bytesPer * channels;
            int frames = dataLen / frameBytes;
            if (frames <= 0) return null;
            float[] mono = new float[frames];
            for (int i = 0; i < frames; i++) {
                int off = dataStart + i * frameBytes;
                float sum = 0;
                for (int c = 0; c < channels; c++) {
                    int p = off + c * bytesPer;
                    float v;
                    if (isFloat && bits == 32) v = bb.getFloat(p);
                    else if (bits == 16) v = bb.getShort(p) / 32768f;
                    else if (bits == 8) v = ((b[p] & 0xff) - 128) / 128f;
                    else if (bits == 24) {
                        int x = (b[p] & 0xff) | ((b[p + 1] & 0xff) << 8) | (b[p + 2] << 16);
                        v = x / 8388608f;
                    } else if (bits == 32) v = bb.getInt(p) / 2147483648f;
                    else return null;
                    sum += v;
                }
                mono[i] = sum / channels;
            }
            Raw r = new Raw();
            r.mono = mono;
            r.rate = rate;
            return r;
        } catch (Throwable t) {
            return null;
        }
    }

    /** MediaExtractor + MediaCodec：mp3 / m4a / aac / ogg / flac / wav(压缩) 等。 */
    private static Raw decodeWithMediaCodec(String path) throws Exception {
        MediaExtractor ex = null;
        MediaCodec codec = null;
        try {
            ex = new MediaExtractor();
            ex.setDataSource(path);
            int track = -1;
            MediaFormat fmt = null;
            for (int i = 0; i < ex.getTrackCount(); i++) {
                MediaFormat mf = ex.getTrackFormat(i);
                String mime = mf.getString(MediaFormat.KEY_MIME);
                if (mime != null && mime.startsWith("audio/")) { track = i; fmt = mf; break; }
            }
            if (track < 0 || fmt == null) throw new Exception("文件里没有音频轨道");
            int srcRate = fmt.containsKey(MediaFormat.KEY_SAMPLE_RATE) ? fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE) : 0;
            int channels = fmt.containsKey(MediaFormat.KEY_CHANNEL_COUNT) ? fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT) : 1;
            String mime = fmt.getString(MediaFormat.KEY_MIME);
            ex.selectTrack(track);
            codec = MediaCodec.createDecoderByType(mime);
            codec.configure(fmt, null, null, 0);
            codec.start();

            MediaCodec.BufferInfo bi = new MediaCodec.BufferInfo();
            boolean inputDone = false, outputDone = false;
            ByteArrayOutputStream pcm = new ByteArrayOutputStream(1 << 20);
            int inChannels = Math.max(1, channels);
            int outChannels = inChannels, outRate = srcRate;
            boolean pcmFloat = false, gotFormat = false;
            long guard = 0;
            long limitBytes = 64L * 1024 * 1024;
            while (!outputDone && guard++ < 5_000_000L) {
                if (!inputDone) {
                    int inIdx = codec.dequeueInputBuffer(10000);
                    if (inIdx >= 0) {
                        ByteBuffer inBuf = codec.getInputBuffer(inIdx);
                        int sz = ex.readSampleData(inBuf, 0);
                        if (sz < 0) {
                            codec.queueInputBuffer(inIdx, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            inputDone = true;
                        } else {
                            codec.queueInputBuffer(inIdx, 0, sz, ex.getSampleTime(), 0);
                            ex.advance();
                        }
                    }
                }
                int outIdx = codec.dequeueOutputBuffer(bi, 10000);
                if (outIdx >= 0) {
                    ByteBuffer outBuf = codec.getOutputBuffer(outIdx);
                    if (outBuf != null && bi.size > 0 && pcm.size() < limitBytes) {
                        byte[] chunk = new byte[bi.size];
                        outBuf.position(bi.offset);
                        outBuf.get(chunk, 0, Math.min(chunk.length, outBuf.remaining()));
                        if (pcmFloat) {
                            ByteBuffer cb = ByteBuffer.wrap(chunk).order(ByteOrder.LITTLE_ENDIAN);
                            int n = chunk.length / 4;
                            for (int i = 0; i < n; i++) {
                                float f = cb.getFloat(i * 4);
                                long s = Math.round(Math.max(-1f, Math.min(1f, f)) * 32767f);
                                pcm.write((int) (s & 0xff));
                                pcm.write((int) ((s >> 8) & 0xff));
                            }
                        } else {
                            pcm.write(chunk, 0, chunk.length);
                        }
                    }
                    codec.releaseOutputBuffer(outIdx, false);
                    if ((bi.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) outputDone = true;
                } else if (outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    gotFormat = true;
                    MediaFormat of = codec.getOutputFormat();
                    if (of.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) outChannels = Math.max(1, of.getInteger(MediaFormat.KEY_CHANNEL_COUNT));
                    if (of.containsKey(MediaFormat.KEY_SAMPLE_RATE)) outRate = of.getInteger(MediaFormat.KEY_SAMPLE_RATE);
                    try {
                        int enc = of.getInteger(MediaFormat.KEY_PCM_ENCODING);
                        pcmFloat = (enc == android.media.AudioFormat.ENCODING_PCM_FLOAT);
                    } catch (Throwable ignored) {}
                } else if (outIdx == MediaCodec.INFO_TRY_AGAIN_LATER) {
                    if (inputDone && bi.size == 0 && guard > 200 && pcm.size() == 0) break;
                }
            }
            byte[] all = pcm.toByteArray();
            if (all.length < 4) throw new Exception("解码失败：没有拿到音频数据");
            boolean maybeFloat = pcmFloat;
            // 保证帧长能被声道数整除，避免尾部残留字节导致错位
            int ch = Math.max(1, outChannels);
            int frameBytes = ch * 2;
            if (maybeFloat) frameBytes = ch * 4;
            int frames = all.length / frameBytes;
            if (frames <= 0) throw new Exception("解码失败：音频为空");
            float[] mono = new float[frames];
            for (int i = 0; i < frames; i++) {
                float sum = 0;
                int off = i * frameBytes;
                for (int c = 0; c < ch; c++) {
                    float v;
                    if (maybeFloat) {
                        int bits = (all[off + c * 4] & 0xff) | ((all[off + c * 4 + 1] & 0xff) << 8)
                                | ((all[off + c * 4 + 2] & 0xff) << 16) | (all[off + c * 4 + 3] << 24);
                        v = Float.intBitsToFloat(bits);
                    } else {
                        int lo = all[off + c * 2] & 0xff;
                        int hi = all[off + c * 2 + 1];
                        v = (short) ((hi << 8) | lo) / 32768f;
                    }
                    sum += v;
                }
                mono[i] = sum / ch;
            }
            Raw r = new Raw();
            r.mono = mono;
            r.rate = outRate > 0 ? outRate : 44100;
            return r;
        } finally {
            try { if (codec != null) codec.stop(); } catch (Throwable ignored) {}
            try { if (codec != null) codec.release(); } catch (Throwable ignored) {}
            try { if (ex != null) ex.release(); } catch (Throwable ignored) {}
        }
    }

    /* ---------------- 处理 ---------------- */

    /** 去掉头尾静音（10ms 帧能量，保留 80ms 缓冲），保留中间停顿。 */
    private static float[] trimSilence(float[] x, int rate) {
        int frame = Math.max(1, rate / 100);
        if (x.length < frame * 4) return x;
        double peak = 0;
        for (float v : x) { double a = Math.abs(v); if (a > peak) peak = a; }
        if (peak <= 1e-4) return x;
        double th = Math.max(0.0025, peak * 0.02);
        int first = -1, last = -1;
        for (int i = 0; i + frame <= x.length; i += frame) {
            double s = 0;
            for (int j = i; j < i + frame; j++) s += (double) x[j] * x[j];
            if (Math.sqrt(s / frame) >= th) { if (first < 0) first = i; last = i + frame; }
        }
        if (first < 0) return x;
        int pad = (int) (rate * 0.08);
        int a = Math.max(0, first - pad), b = Math.min(x.length, last + pad);
        if (a == 0 && b == x.length) return x;
        float[] out = new float[b - a];
        System.arraycopy(x, a, out, 0, out.length);
        return out;
    }

    /** 按 95 分位幅度归一化到 0.7 峰值（最多放大约 8 倍），再限幅到 0.95。 */
    private static float[] normalize(float[] x) {
        if (x.length == 0) return x;
        float[] abs = new float[x.length];
        for (int i = 0; i < x.length; i++) abs[i] = Math.abs(x[i]);
        Arrays.sort(abs);
        float p95 = abs[Math.min(abs.length - 1, (int) ((abs.length - 1) * 0.95))];
        if (p95 < 1e-5f) return x;
        float gain = Math.min(8f, 0.7f / p95);
        float[] out = new float[x.length];
        for (int i = 0; i < x.length; i++) {
            float v = x[i] * gain;
            out[i] = v > 0.95f ? 0.95f : (v < -0.95f ? -0.95f : v);
        }
        return out;
    }

    /** 在超长录音里找能量最足、且不是全静音的一段（按 500ms 窗口打分）。 */
    private static int bestWindow(float[] x, int rate, int win) {
        if (x.length <= win) return 0;
        int hop = Math.max(1, rate / 2);
        int step = Math.max(1, (x.length - win) / 200 + 1);
        int best = 0;
        double bestScore = -1;
        for (int start = 0; start + win <= x.length; start += step) {
            double s = 0;
            for (int j = start; j < start + win; j += hop) {
                double f = 0;
                int e = Math.min(x.length, j + hop);
                for (int k = j; k < e; k++) f += (double) x[k] * x[k];
                s += f;
            }
            // 偏向中间：越靠后略扣一点，避免总是取到尾部的重复段
            double score = s - start * 1e-9;
            if (score > bestScore) { bestScore = score; best = start; }
        }
        return best;
    }

    /** 线性插值重采样，降采样前做三点平滑当抗混叠。 */
    private static float[] resample(float[] x, int from, int to) {
        if (from == to || x.length == 0) return x;
        int outLen = (int) Math.max(1, Math.round((double) x.length * to / from));
        float[] src = x;
        if (from > to * 1.5) {
            src = new float[x.length];
            for (int i = 0; i < x.length; i++) {
                float a = x[Math.max(0, i - 1)], b = x[i], c = x[Math.min(x.length - 1, i + 1)];
                src[i] = (a + b + b + c) / 4f;
            }
        }
        float[] out = new float[outLen];
        double step = (double) from / to;
        double pos = 0;
        for (int i = 0; i < outLen; i++) {
            int i0 = (int) pos;
            float f = (float) (pos - i0);
            float s0 = src[Math.min(src.length - 1, Math.max(0, i0))];
            float s1 = src[Math.min(src.length - 1, i0 + 1)];
            out[i] = s0 * (1 - f) + s1 * f;
            pos += step;
        }
        return out;
    }

    private static byte[] toWav(float[] samples, int rate) {
        int dataLen = samples.length * 2;
        ByteBuffer bb = ByteBuffer.allocate(44 + dataLen).order(ByteOrder.LITTLE_ENDIAN);
        bb.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        bb.putInt(36 + dataLen);
        bb.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        bb.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        bb.putInt(16);
        bb.putShort((short) 1);
        bb.putShort((short) 1);
        bb.putInt(rate);
        bb.putInt(rate * 2);
        bb.putShort((short) 2);
        bb.putShort((short) 16);
        bb.put("data".getBytes(StandardCharsets.US_ASCII));
        bb.putInt(dataLen);
        for (float s : samples) {
            int v = Math.round(s * 32767f);
            if (v > 32767) v = 32767; else if (v < -32768) v = -32768;
            bb.putShort((short) v);
        }
        return bb.array();
    }

    private static double rms(float[] x) {
        if (x.length == 0) return 0;
        double s = 0;
        for (float v : x) s += (double) v * v;
        return Math.sqrt(s / x.length);
    }
}
