package com.zhuoban.pet;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Iterator;

@CapacitorPlugin(name = "NetFetch")
public class NetFetchPlugin extends Plugin {

    @PluginMethod
    public void get(PluginCall call) {
        final String url = call.getString("url");
        if (url == null || url.isEmpty()) {
            call.reject("缺少 url");
            return;
        }
        final JSObject headers = call.getObject("headers");
        final boolean binary = call.getBoolean("binary", false);
        final String method = "POST".equalsIgnoreCase(call.getString("method", "GET")) ? "POST" : "GET";
        final String body = call.getString("body");
        new Thread(() -> {
            HttpURLConnection conn = null;
            try {
                URL u = new URL(url);
                conn = (HttpURLConnection) u.openConnection();
                conn.setRequestMethod(method);
                conn.setConnectTimeout(15000);
                conn.setReadTimeout(60000);
                conn.setInstanceFollowRedirects(true);
                conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36");
                conn.setRequestProperty("Accept-Encoding", "identity");
                if (headers != null) {
                    Iterator<String> it = headers.keys();
                    while (it.hasNext()) {
                        String k = it.next();
                        String v = headers.optString(k, "");
                        if (!v.isEmpty()) conn.setRequestProperty(k, v);
                    }
                }
                if ("POST".equals(method) && body != null) {
                    conn.setDoOutput(true);
                    conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                    byte[] payload = body.getBytes(StandardCharsets.UTF_8);
                    conn.setFixedLengthStreamingMode(payload.length);
                    OutputStream os = conn.getOutputStream();
                    try { os.write(payload); } finally { os.close(); }
                }
                int code = conn.getResponseCode();
                InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
                String data = "";
                if (in != null) {
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    byte[] buf = new byte[8192];
                    int n;
                    while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                    in.close();
                    if (binary) {
                        data = android.util.Base64.encodeToString(bos.toByteArray(), android.util.Base64.NO_WRAP);
                    } else {
                        data = new String(bos.toByteArray(), StandardCharsets.UTF_8);
                    }
                }
                JSObject ret = new JSObject();
                ret.put("status", code);
                ret.put("data", data);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("网络请求失败：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
            } finally {
                if (conn != null) conn.disconnect();
            }
        }).start();
    }

    /**
     * 以 JSON 请求兼容 /chat/completions 的接口（POST）。返回 { status, text }，
     * 让管理端的 Node 后端可以代理转发，避免浏览器跨域限制。
     */
    @PluginMethod
    public void postJson(PluginCall call) {
        final String url = call.getString("url");
        final String body = call.getString("body");
        final JSObject headers = call.getObject("headers");
        if (url == null || url.isEmpty()) { call.reject("缺少 url"); return; }
        final String payload = body == null ? "{}" : body;
        new Thread(() -> {
            HttpURLConnection conn = null;
            try {
                URL u = new URL(url);
                conn = (HttpURLConnection) u.openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(15000);
                conn.setReadTimeout(120000);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                if (headers != null) {
                    Iterator<String> it = headers.keys();
                    while (it.hasNext()) {
                        String k = it.next();
                        String v = headers.optString(k, "");
                        if (!v.isEmpty()) conn.setRequestProperty(k, v);
                    }
                }
                byte[] bytes = payload.getBytes(StandardCharsets.UTF_8);
                conn.setFixedLengthStreamingMode(bytes.length);
                OutputStream os = conn.getOutputStream();
                try { os.write(bytes); } finally { os.close(); }
                int code = conn.getResponseCode();
                InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
                StringBuilder sb = new StringBuilder();
                if (in != null) {
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    byte[] buf = new byte[8192];
                    int n;
                    while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                    in.close();
                    sb.append(new String(bos.toByteArray(), StandardCharsets.UTF_8));
                }
                JSObject ret = new JSObject();
                ret.put("status", code);
                ret.put("text", sb.toString());
                call.resolve(ret);
            } catch (Exception e) {
                call.reject("网络请求失败：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
            } finally {
                if (conn != null) conn.disconnect();
            }
        }).start();
    }

    /** 占位：可选的 JSON 解析工具（供以后扩展，当前未使用）。 */
    public static JSONObject parse(String s) {
        try { return new JSONObject(s); } catch (Exception e) { return new JSONObject(); }
    }
}
