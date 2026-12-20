package com.zhuoban.pet;

import android.app.Activity;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.annotation.ActivityCallback;
import android.content.ContentResolver;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.webkit.MimeTypeMap;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;

/**
 * 自建角色（用户上传的十二张动作图）本地存储。
 * 存在应用私有目录 files/avatars/<id>/ 下，与内置 assets 中的角色同构：
 *   meta.json + front.png / read.png / ... （每个动作一个 png）。
 */
@CapacitorPlugin(name = "LocalAvatar")
public class LocalAvatarPlugin extends Plugin {

    public static final String[] FRAME_NAMES = {"front", "read", "think", "talk", "wave", "tea", "happy", "care", "curious", "serious", "write", "nap"};

    private File root() {
        File dir = new File(getContext().getFilesDir(), "avatars");
        if (!dir.exists()) dir.mkdirs();
        return dir;
    }

    private static String safeId(String id) {
        if (id == null) return null;
        String s = id.trim();
        if (!s.matches("[a-z0-9_]{1,40}")) return null;
        if (!s.startsWith("local_")) return null;
        return s;
    }

    private File avatarDir(String id) {
        if (id == null) return null;
        if (!id.matches("[a-z0-9_]{1,40}")) return null;
        return new File(root(), id);
    }

    /**
     * 声线存储 ID：自建角色 local_* 用自身目录；内置角色的自定义声线放在 custom_<avatarId>/ 目录。
     * 只接受 local_* 或 custom_*，避免误写内置覆盖目录（files/avatars/<builtinId>/ 只放图片）。
     */
    private static String voiceSafeId(String raw) {
        String s = raw == null ? null : raw.trim();
        if (s == null || !s.matches("[a-z0-9_]{1,40}")) return null;
        if (!s.startsWith("local_") && !s.startsWith("custom_")) return null;
        return s;
    }

    /** 判断目录里是否存有图片（内置角色的覆盖目录）或 meta.json（自建/脏数据），有则不允许当作声线目录。 */
    private static boolean hasCoreFiles(File dir) {
        if (dir == null || !dir.isDirectory()) return false;
        File[] kids = dir.listFiles();
        if (kids == null) return false;
        for (File k : kids) {
            if (!k.isFile()) continue;
            String nm = k.getName();
            if (nm.endsWith(".png") || "meta.json".equals(nm)) return true;
        }
        return false;
    }

    @PluginMethod
    public void list(PluginCall call) {
        JSArray arr = new JSArray();
        File[] dirs = root().listFiles();
        if (dirs != null) {
            for (File d : dirs) {
                if (!d.isDirectory()) continue;
                File meta = new File(d, "meta.json");
                File front = new File(d, "front.png");
                if (!meta.exists() || !front.exists()) continue;
                try {
                    String raw = readText(meta);
                    JSONObject m = new JSONObject(raw);
                    JSObject o = new JSObject();
                    o.put("id", d.getName());
                    o.put("name", m.optString("name", d.getName()));
                    o.put("dir", "file://" + d.getAbsolutePath());
                    o.put("meta", m);
                    int count = 0;
                    for (String f : FRAME_NAMES) if (new File(d, f + ".png").exists()) count++;
                    o.put("frames", count);
                    File vw = new File(d, "voice.wav");
                    boolean hasVoice = vw.exists() && vw.length() > 1000L;
                    o.put("hasVoice", hasVoice);
                    if (hasVoice) {
                        File vt = new File(d, "voice.txt");
                        o.put("voiceText", vt.exists() ? readText(vt).trim() : "");
                        o.put("voiceSec", Math.max(0, Math.round((vw.length() - 44) / 48000.0 * 10.0) / 10.0));
                    }
                    arr.put(o);
                } catch (Exception ignored) {}
            }
        }
        JSObject ret = new JSObject();
        ret.put("avatars", arr);
        call.resolve(ret);
    }

    /** 一次性保存一个角色的 meta 与 12 张图（base64 png）。调用前前端已压缩为 448x448 JPEG。 */
    @PluginMethod
    public void save(PluginCall call) {
        String id = safeId(call.getString("id"));
        if (id == null) { call.reject("角色 ID 不合法"); return; }
        String name = call.getString("name", "");
        if (name == null) name = "";
        name = name.trim();
        if (name.isEmpty()) name = "新角色";
        if (name.length() > 16) name = name.substring(0, 16);
        JSONObject data = call.getData();
        JSONObject metaObj = data.optJSONObject("meta");
        JSONObject framesObj = data.optJSONObject("frames");
        if (framesObj == null) { call.reject("缺少角色图片"); return; }
        // 先用内存拼好整份角色文件，全部成功后再落盘，避免半途失败留下残缺角色
        java.util.LinkedHashMap<String, byte[]> files = new java.util.LinkedHashMap<>();
        try {
            JSONObject m = metaObj != null ? new JSONObject(metaObj.toString()) : new JSONObject();
            m.put("name", name);
            if (!m.has("persona")) m.put("persona", "");
            if (!m.has("memories")) m.put("memories", new JSONArray());
            files.put("meta.json", m.toString().getBytes(StandardCharsets.UTF_8));
            for (String f : FRAME_NAMES) {
                String b64 = framesObj.optString(f, "");
                if (b64 == null || b64.isEmpty()) continue;
                int comma = b64.indexOf(',');
                if (comma >= 0) b64 = b64.substring(comma + 1);
                byte[] bytes = Base64.decode(b64, Base64.DEFAULT);
                if (bytes == null || bytes.length == 0) continue;
                files.put(f + ".png", bytes);
            }
            if (!files.containsKey("front.png")) throw new Exception("缺少正脸图");
        } catch (Exception e) {
            call.reject("保存角色失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            return;
        }

        File dir = avatarDir(id);
        File tmp = new File(root(), id + ".tmp");
        try {
            if (tmp.exists()) deleteDir(tmp);
            if (!tmp.mkdirs()) throw new Exception("无法创建目录");
            int saved = 0;
            for (java.util.Map.Entry<String, byte[]> en : files.entrySet()) {
                FileOutputStream os = new FileOutputStream(new File(tmp, en.getKey()));
                try { os.write(en.getValue()); } finally { os.close(); }
                if (!"meta.json".equals(en.getKey())) saved++;
            }
            deleteDir(dir);
            if (!tmp.renameTo(dir)) throw new Exception("写入角色目录失败");
            JSObject ret = new JSObject();
            ret.put("id", id);
            ret.put("dir", "file://" + dir.getAbsolutePath());
            ret.put("frames", saved);
            call.resolve(ret);
        } catch (Exception e) {
            deleteDir(tmp);
            call.reject("保存角色失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
        }
    }

    @PluginMethod
    public void remove(PluginCall call) {
        String id = safeId(call.getString("id"));
        if (id == null) { call.reject("角色 ID 不合法"); return; }
        File dir = avatarDir(id);
        boolean ok = true;
        try { deleteDir(dir); } catch (Throwable e) { ok = false; }
        JSObject ret = new JSObject();
        ret.put("removed", ok);
        call.resolve(ret);
    }

    /**
     * 替换已有角色的动作图（编辑角色用）：
     *  - 自建角色（local_*）：把传入的帧写到该角色目录里，保留 meta.json / voice.wav / voice.txt
     *  - 内置角色（如 default、av_xxx）：从 assets 拷一份 12 张图到 files/avatars/<id>/ 作为覆盖目录，
     *    之后前端 avatarUrl 与 OverlayPetService 都会优先读这个覆盖目录
     * frames 里缺的帧沿用“当前图”（覆盖目录或 assets）；必须至少有一张有效图。
     */
    @PluginMethod
    public void replaceFrames(PluginCall call) {
        final String id = call.getString("id");
        if (id == null) { call.reject("角色 ID 不合法"); return; }
        final String sid = id.trim();
        if (sid.length() > 40 || !sid.matches("[a-z0-9_]+")) { call.reject("角色 ID 不合法"); return; }
        final boolean isLocal = sid.startsWith("local_");
        JSONObject framesObj = call.getData().optJSONObject("frames");
        if (framesObj == null) { call.reject("缺少角色图片"); return; }

        // 先把本次传入的帧解码好（base64 -> bytes）
        final java.util.LinkedHashMap<String, byte[]> incoming = new java.util.LinkedHashMap<>();
        try {
            for (String f : FRAME_NAMES) {
                String b64 = framesObj.optString(f, "");
                if (b64 == null || b64.isEmpty()) continue;
                int comma = b64.indexOf(',');
                if (comma >= 0) b64 = b64.substring(comma + 1);
                byte[] bytes = Base64.decode(b64, Base64.DEFAULT);
                if (bytes == null || bytes.length == 0) throw new Exception("图片 " + f + " 损坏");
                incoming.put(f, bytes);
            }
        } catch (Exception e) {
            call.reject("替换角色图片失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            return;
        }
        if (incoming.isEmpty()) { call.reject("没有需要替换的图片"); return; }
        if (isLocal) {
            File dir0 = new File(root(), sid);
            if (!dir0.isDirectory()) { call.reject("找不到该角色"); return; }
        }

        new Thread(() -> {
            try {
                File target = new File(root(), sid);
                // 组装最终 12 张：传入的优先；其余帧取“当前图”（自建=自己目录；内置=旧的覆盖目录，没有则 assets）
                java.util.LinkedHashMap<String, byte[]> finalFrames = new java.util.LinkedHashMap<>();
                String assetBase = "public/avatars/" + sid + "/";
                for (String f : FRAME_NAMES) {
                    byte[] cur = incoming.get(f);
                    if (cur == null) {
                        File pf = new File(target, f + ".png");
                        if (pf.isFile()) cur = readBytes(pf);
                    }
                    if (cur == null && !isLocal && target.isDirectory()) {
                        try (java.io.InputStream in = getContext().getAssets().open(assetBase + f + ".webp")) {
                            cur = readAll(in);
                        } catch (Exception e1) {
                            try (java.io.InputStream in = getContext().getAssets().open(assetBase + f + ".png")) {
                                cur = readAll(in);
                            } catch (Exception ignored) {}
                        }
                    }
                    if (cur != null && cur.length > 0) finalFrames.put(f + ".png", cur);
                }
                if (!finalFrames.containsKey("front.png")) throw new Exception("缺少正脸图");

                File tmp = new File(root(), sid + ".frames.tmp");
                if (tmp.exists()) deleteDir(tmp);
                if (!tmp.mkdirs()) throw new Exception("无法创建目录");
                FileOutputStream os;
                for (java.util.Map.Entry<String, byte[]> en : finalFrames.entrySet()) {
                    os = new FileOutputStream(new File(tmp, en.getKey()));
                    try { os.write(en.getValue()); } finally { os.close(); }
                }
                // 自建角色：先把 meta.json 和 voice* 搬进新目录，再整体替换
                // 内置角色：如果之前改过图，旧的覆盖目录里只有图片（若含 meta.json 则整目录保留）——统一走“保留非图片文件”
                if (target.isDirectory()) {
                    File[] kids = target.listFiles();
                    if (kids != null) for (File k : kids) {
                        if (!k.isFile()) continue;
                        String nm = k.getName();
                        if (nm.endsWith(".png")) continue;
                        copyFile(k, new File(tmp, nm));
                    }
                }
                deleteDir(target);
                if (!tmp.renameTo(target)) throw new Exception("写入角色目录失败");
                JSObject ret = new JSObject();
                ret.put("id", sid);
                ret.put("dir", "file://" + target.getAbsolutePath());
                ret.put("frames", finalFrames.size());
                call.resolve(ret);
            } catch (Exception e) {
                deleteDir(new File(root(), sid + ".frames.tmp"));
                call.reject("替换角色图片失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    /**
     * 恢复内置角色的默认动作图：删掉 files/avatars/<id>/ 下的 png 覆盖（只允许非 local_ 的内置角色），
     * 若目录里没有 meta.json 等其它文件就整体删掉，让前端/桌宠回到 assets 原图。
     */
    @PluginMethod
    public void resetFrames(PluginCall call) {
        final String id = call.getString("id");
        if (id == null) { call.reject("角色 ID 不合法"); return; }
        final String sid = id.trim();
        if (sid.length() > 40 || !sid.matches("[a-z0-9_]+")) { call.reject("角色 ID 不合法"); return; }
        if (sid.startsWith("local_")) { call.reject("只能恢复内置角色的图片"); return; }
        final File dir = new File(root(), sid);
        if (!dir.isDirectory()) { call.resolve(new JSObject().put("reset", true)); return; }
        new Thread(() -> {
            try {
                File[] children = dir.listFiles();
                if (children != null) for (File c : children) {
                    if (c.isFile() && c.getName().endsWith(".png")) c.delete();
                }
                children = dir.listFiles();
                if (children == null || children.length == 0) deleteDir(dir);
                call.resolve(new JSObject().put("reset", true));
            } catch (Exception e) {
                call.reject("恢复默认图片失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    /**
     * 只更新 meta.json（编辑已有角色的名字、人设、原著记忆），不动十二张图和录音。
     */
    @PluginMethod
    public void updateMeta(PluginCall call) {
        final String id = safeId(call.getString("id"));
        if (id == null) { call.reject("角色 ID 不合法"); return; }
        final File dir = avatarDir(id);
        if (dir == null || !dir.isDirectory()) { call.reject("找不到该角色"); return; }
        new Thread(() -> {
            try {
                JSONObject m = new JSONObject();
                File mf = new File(dir, "meta.json");
                if (mf.exists()) {
                    try { m = new JSONObject(readText(mf)); } catch (Exception ignored) {}
                }
                JSONObject patch = call.getData().optJSONObject("meta");
                if (patch != null) {
                    java.util.Iterator<String> it = patch.keys();
                    while (it.hasNext()) {
                        String k = it.next();
                        if ("name".equals(k) || "persona".equals(k) || "memories".equals(k)) m.put(k, patch.opt(k));
                    }
                }
                String name = call.getString("name", null);
                if (name == null) name = m.optString("name", "");
                name = name == null ? "" : name.trim();
                if (name.isEmpty()) name = "新角色";
                if (name.length() > 16) name = name.substring(0, 16);
                m.put("name", name);
                File tmp = new File(dir, "meta.json.tmp");
                FileOutputStream os = new FileOutputStream(tmp);
                try { os.write(m.toString().getBytes(StandardCharsets.UTF_8)); } finally { os.close(); }
                if (mf.exists()) mf.delete();
                if (!tmp.renameTo(mf)) throw new Exception("写入 meta.json 失败");
                JSObject ret = new JSObject();
                ret.put("id", id);
                ret.put("name", name);
                ret.put("meta", m);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("保存角色信息失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    /**
     * 打开系统文件选择器挑一段录音。返回的 { "uri": "content://..." } 交给 importAudio 复制到私有目录，
     * 避免把大文件经 base64 穿过 JS 桥。
     */
    @PluginMethod
    public void pickAudio(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("audio/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        try {
            startActivityForResult(call, intent, "onPickAudio");
        } catch (Exception e) {
            call.reject("无法打开文件选择器：" + e.getMessage());
        }
    }

    @ActivityCallback
    private void onPickAudio(PluginCall call, ActivityResult result) {
        if (call == null) return;
        try {
            if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null || result.getData().getData() == null) {
                call.resolve(new JSObject().put("cancelled", true));
                return;
            }
            Uri uri = result.getData().getData();
            JSObject ret = new JSObject();
            ret.put("uri", uri.toString());
            ret.put("name", displayName(uri));
            ret.put("size", fileSize(uri));
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("选择文件失败：" + e.getMessage());
        }
    }

    /** 把系统选择器返回的 content:// 复制到 files/avatars/<id>/voice_src.<ext>，返回绝对路径供 ZipVoice.prepareVoice 转码。 */
    @PluginMethod
    public void importAudio(PluginCall call) {
        final String id = voiceSafeId(call.getString("id"));
        final String uriStr = call.getString("uri");
        if (id == null) { call.reject("角色 ID 不合法"); return; }
        if (uriStr == null || uriStr.isEmpty()) { call.reject("缺少文件 URI"); return; }
        final String display = call.getString("name", "");
        // 内置角色声线目录 custom_<id>：绝不能是已经带图片/meta 的目录（例如历史上某个同名目录）
        if (hasCoreFiles(avatarDir(id))) { call.reject("该角色目录不是声线目录"); return; }
        new Thread(() -> {
            try {
                Uri uri = Uri.parse(uriStr);
                File dir = avatarDir(id);
                if (!dir.exists()) dir.mkdirs();
                String ext = "bin";
                String nameLower = (display == null ? "" : display).toLowerCase();
                int dot = nameLower.lastIndexOf('.');
                if (dot >= 0 && dot < nameLower.length() - 1) ext = nameLower.substring(dot + 1);
                if (!ext.matches("[a-z0-9]{1,8}")) {
                    String mime = getContext().getContentResolver().getType(uri);
                    String m = mime == null ? null : MimeTypeMap.getSingleton().getExtensionFromMimeType(mime);
                    ext = m != null ? m : "bin";
                }
                File dst = new File(dir, "voice_src." + ext);
                ContentResolver cr = getContext().getContentResolver();
                java.io.InputStream in = cr.openInputStream(uri);
                if (in == null) throw new Exception("无法读取所选录音");
                try (java.io.FileOutputStream out = new java.io.FileOutputStream(dst)) {
                    byte[] buf = new byte[1 << 16];
                    long total = 0;
                    int n;
                    while ((n = in.read(buf)) > 0) {
                        total += n;
                        if (total > 300L * 1024 * 1024) throw new Exception("录音文件太大");
                        out.write(buf, 0, n);
                    }
                } finally { try { in.close(); } catch (Throwable ignored) {} }
                JSObject ret = new JSObject();
                ret.put("path", dst.getAbsolutePath());
                ret.put("ext", ext);
                ret.put("bytes", dst.length());
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("读取录音失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    /**
     * 打开系统文件选择器挑一个 TXT 文本文件（读书功能用）。
     * 返回 { uri, name, size, path }：同时复制到 files/books/ 下并返回绝对路径，
     * 前端读取原文用于解码（UTF-8 / UTF-8 BOM / UTF-16 / GB18030）。
     */
    @PluginMethod
    public void pickTxt(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("text/*");
        intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"text/plain", "text/*", "application/octet-stream"});
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        try {
            startActivityForResult(call, intent, "onPickTxt");
        } catch (Exception e) {
            call.reject("无法打开文件选择器：" + e.getMessage());
        }
    }

    @ActivityCallback
    private void onPickTxt(PluginCall call, ActivityResult result) {
        if (call == null) return;
        try {
            if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null || result.getData().getData() == null) {
                call.resolve(new JSObject().put("cancelled", true));
                return;
            }
            Uri uri = result.getData().getData();
            String name = displayName(uri);
            if (name == null || name.trim().isEmpty()) name = "book.txt";
            final String fname = name;
            final String uriStr = uri.toString();
            new Thread(() -> {
                try {
                    ContentResolver cr = getContext().getContentResolver();
                    java.io.InputStream in = cr.openInputStream(uri);
                    if (in == null) throw new Exception("无法读取所选文本");
                    File dir = new File(getContext().getFilesDir(), "books");
                    if (!dir.exists()) dir.mkdirs();
                    // 用文件名（清理危险字符）+ 短哈希，避免重名覆盖；
                    // 同一本书重复选择（同一 uri 或不同 uri 但内容相同）复用同一个落盘文件，避免 books/ 下留多份副本
                    String safe = fname.replaceAll("[\\\\/:*?\"<>|\\r\\n]", "_");
                    if (safe.length() > 60) safe = safe.substring(0, 60);
                    String prefix = Integer.toHexString(uriStr.hashCode()) + "_";
                    if (safe.length() > 0) {
                        File[] olds = dir.listFiles();
                        if (olds != null) {
                            java.io.File target = null;
                            for (File of : olds) {
                                if (of.isFile() && of.getName().endsWith("_" + safe)) {
                                    target = of; prefix = of.getName().substring(0, of.getName().length() - safe.length()); break;
                                }
                            }
                            if (target == null) target = new File(dir, prefix + safe);
                            if (target.exists()) target.delete();
                        }
                    }
                    File dst = new File(dir, prefix + safe);
                    long total = 0;
                    try (java.io.FileOutputStream out = new java.io.FileOutputStream(dst)) {
                        byte[] buf = new byte[1 << 16];
                        int n;
                        while ((n = in.read(buf)) > 0) {
                            total += n;
                            if (total > 24L * 1024 * 1024) throw new Exception("文件太大（超过 20MB），请换一个小一点的 TXT。");
                            out.write(buf, 0, n);
                        }
                    } finally { try { in.close(); } catch (Throwable ignored) {} }
                    JSObject ret = new JSObject();
                    ret.put("name", fname);
                    ret.put("path", dst.getAbsolutePath());
                    ret.put("size", total);
                    ret.put("uri", uriStr);
                    call.resolve(ret);
                } catch (Exception e) {
                    call.reject("读取文本失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
                }
            }).start();
        } catch (Exception e) {
            call.reject("选择文件失败：" + e.getMessage());
        }
    }

    /** 读取 pickTxt 复制到应用私有目录的文本文件原始字节（base64），由前端解码。 */
    @PluginMethod
    public void readBytes(PluginCall call) {
        final String path = call.getString("path");
        if (path == null || path.isEmpty()) { call.reject("缺少文件路径"); return; }
        final File f = new File(path);
        new Thread(() -> {
            try {
                File books = new File(getContext().getFilesDir(), "books");
                if (!f.isFile()) { call.reject("找不到文本文件"); return; }
                String canon = f.getCanonicalPath();
                String canonDir = books.getCanonicalPath();
                if (!canon.startsWith(canonDir)) { call.reject("文件路径不合法"); return; }
                long len = f.length();
                if (len > 24L * 1024 * 1024) { call.reject("文件太大（超过 20MB），请换一个小一点的 TXT。"); return; }
                byte[] b = readBytes(f);
                if (b == null) throw new Exception("读取文件失败");
                JSObject ret = new JSObject();
                ret.put("base64", Base64.encodeToString(b, Base64.NO_WRAP));
                ret.put("size", b.length);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("读取文本失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    /** 删除书架里移除的书：只允许删 files/books/ 下 pickTxt 复制的私有副本。 */
    @PluginMethod
    public void removeBook(PluginCall call) {
        final String path = call.getString("path");
        if (path == null || path.isEmpty()) { call.reject("缺少文件路径"); return; }
        final File f = new File(path);
        new Thread(() -> {
            try {
                File books = new File(getContext().getFilesDir(), "books");
                String canonDir = books.getCanonicalPath();
                String canon = f.getCanonicalPath();
                boolean removed = false;
                if (f.isFile() && canon.startsWith(canonDir + File.separator)) removed = f.delete();
                JSObject ret = new JSObject();
                ret.put("removed", removed);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("删除文本失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    /**
     * 从系统相册/文件选择器挑一张背景图（主题背景用）。
     * 返回 { uri, name, size }（content:// 可直接给 <img> 显示），取消时 { cancelled: true }。
     */
    @PluginMethod
    public void pickBackgroundImage(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("image/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        try {
            startActivityForResult(call, intent, "onPickBackgroundImage");
        } catch (Exception e) {
            call.reject("无法打开图片选择器：" + e.getMessage());
        }
    }

    @ActivityCallback
    private void onPickBackgroundImage(PluginCall call, ActivityResult result) {
        if (call == null) return;
        try {
            if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null || result.getData().getData() == null) {
                call.resolve(new JSObject().put("cancelled", true));
                return;
            }
            Uri uri = result.getData().getData();
            JSObject ret = new JSObject();
            ret.put("uri", uri.toString());
            ret.put("name", displayName(uri));
            ret.put("size", fileSize(uri));
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("选择图片失败：" + e.getMessage());
        }
    }

    /**
     * 把一段 base64 内容写入应用私有目录 files/exports/<subDir>/<name>（语音导出等），返回绝对路径。
     * subDir 只允许 [a-z0-9_]，name 会被清理危险字符。
     */
    @PluginMethod
    public void writeExport(PluginCall call) {
        final String b64 = call.getString("base64");
        String sub = call.getString("subDir", "exports");
        String name = call.getString("name", "export.bin");
        if (b64 == null || b64.isEmpty()) { call.reject("缺少文件内容"); return; }
        if (sub == null || !sub.matches("[a-z0-9_]{1,24}")) sub = "exports";
        if (name == null) name = "export.bin";
        name = name.replaceAll("[\\\\/:*?\"<>|\\r\\n]", "_").trim();
        if (name.isEmpty()) name = "export.bin";
        if (name.length() > 80) name = name.substring(0, 80);
        final String subDir = sub, fileName = name;
        new Thread(() -> {
            try {
                byte[] data = Base64.decode(b64, Base64.DEFAULT);
                File dir = new File(getContext().getFilesDir(), "exports/" + subDir);
                if (!dir.exists()) dir.mkdirs();
                File dst = new File(dir, fileName);
                try (FileOutputStream out = new FileOutputStream(dst)) { out.write(data); }
                JSObject ret = new JSObject();
                ret.put("path", dst.getAbsolutePath());
                ret.put("bytes", data.length);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("保存文件失败：" + (e.getMessage() != null ? e.getMessage() : e.toString()));
            }
        }).start();
    }

    private String displayName(Uri uri) {
        Cursor c = null;
        try {
            c = getContext().getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null);
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0) return c.getString(idx);
            }
        } catch (Throwable ignored) {} finally { try { if (c != null) c.close(); } catch (Throwable ignored) {} }
        String p = uri.getLastPathSegment();
        return p == null ? "audio" : p;
    }

    private long fileSize(Uri uri) {
        Cursor c = null;
        try {
            c = getContext().getContentResolver().query(uri, new String[]{OpenableColumns.SIZE}, null, null, null);
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.SIZE);
                if (idx >= 0 && !c.isNull(idx)) return c.getLong(idx);
            }
        } catch (Throwable ignored) {} finally { try { if (c != null) c.close(); } catch (Throwable ignored) {} }
        return 0;
    }

    private static byte[] readBytes(File f) {
        try (java.io.FileInputStream in = new java.io.FileInputStream(f)) { return readAll(in); } catch (Exception e) { return null; }
    }

    private static byte[] readAll(java.io.InputStream in) throws java.io.IOException {
        java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
        return bos.toByteArray();
    }

    private static void copyFile(File src, File dst) throws Exception {
        byte[] b = readBytes(src);
        if (b == null) return;
        FileOutputStream os = new FileOutputStream(dst);
        try { os.write(b); } finally { os.close(); }
    }

    private static String readText(File f) throws Exception {
        java.io.FileInputStream is = new java.io.FileInputStream(f);
        try {
            byte[] buf = new byte[(int) f.length()];
            int off = 0;
            while (off < buf.length) {
                int n = is.read(buf, off, buf.length - off);
                if (n < 0) break;
                off += n;
            }
            return new String(buf, 0, off, StandardCharsets.UTF_8);
        } finally { is.close(); }
    }

    private void deleteDir(File dir) {
        if (dir == null || !dir.exists()) return;
        File[] kids = dir.listFiles();
        if (kids != null) for (File k : kids) { if (k.isDirectory()) deleteDir(k); else k.delete(); }
        dir.delete();
    }
}
