package com.zhuoban.pet;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import androidx.core.content.ContextCompat;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "OverlayPet")
public class OverlayPetPlugin extends Plugin {

    private SharedPreferences prefs() {
        return getContext().getSharedPreferences("zb_pet", Context.MODE_PRIVATE);
    }

    @PluginMethod
    public void hasPermission(PluginCall call) {
        boolean granted = Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(getContext());
        JSObject ret = new JSObject();
        ret.put("granted", granted);
        call.resolve(ret);
    }

    @PluginMethod
    public void requestPermission(PluginCall call) {
        try {
            if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(getContext())) {
                Intent intent = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + getContext().getPackageName()));
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                getContext().startActivity(intent);
            }
            JSObject ret = new JSObject();
            ret.put("requested", true);
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("无法打开悬浮窗权限设置：" + e.getMessage());
        }
    }

    @PluginMethod
    public void isRunning(PluginCall call) {
        JSObject ret = new JSObject();
        ret.put("running", OverlayPetService.RUNNING);
        call.resolve(ret);
    }

    @PluginMethod
    public void start(PluginCall call) {
        if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(getContext())) {
            call.reject("需要先开启“显示在其他应用的上层”权限");
            return;
        }
        String avatar = call.getString("avatar", "default");
        if (avatar == null || avatar.isEmpty()) avatar = "default";
        Integer size = call.getInt("size");
        prefs().edit().putString("avatar", avatar)
                .putInt("size", size != null ? OverlayPetService.clampSize(size) : prefs().getInt("size", OverlayPetService.DEFAULT_SIZE_DP))
                .apply();
        try {
            Context ctx = getContext();
            Intent intent = new Intent(ctx, OverlayPetService.class);
            intent.setAction(OverlayPetService.ACTION_START);
            intent.putExtra("avatar", avatar);
            intent.putExtra("size", prefs().getInt("size", OverlayPetService.DEFAULT_SIZE_DP));
            intent.putExtra("foreground", true);
            ContextCompat.startForegroundService(ctx, intent);
            // Android 13+ 通知权限（不阻塞服务启动）
            try {
                if (Build.VERSION.SDK_INT >= 33) {
                    Activity activity = getActivity();
                    if (activity != null && ContextCompat.checkSelfPermission(activity, Manifest.permission.POST_NOTIFICATIONS)
                            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                        activity.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 4102);
                    }
                }
            } catch (Throwable ignored) {}
            JSObject ret = new JSObject();
            ret.put("started", true);
            call.resolve(ret);
        } catch (Exception e) {
            call.reject("启动悬浮桌宠失败：" + e.getMessage());
        }
    }

    @PluginMethod
    public void update(PluginCall call) {
        String avatar = call.getString("avatar");
        Integer size = call.getInt("size");
        SharedPreferences.Editor ed = prefs().edit();
        if (avatar != null && !avatar.isEmpty()) ed.putString("avatar", avatar);
        if (size != null) ed.putInt("size", OverlayPetService.clampSize(size));
        ed.apply();
        if (OverlayPetService.RUNNING) {
            try {
                Intent intent = new Intent(getContext(), OverlayPetService.class);
                intent.setAction(OverlayPetService.ACTION_UPDATE);
                if (avatar != null && !avatar.isEmpty()) intent.putExtra("avatar", avatar);
                if (size != null) intent.putExtra("size", OverlayPetService.clampSize(size));
                getContext().startService(intent);
            } catch (Exception ignored) {}
        }
        JSObject ret = new JSObject();
        ret.put("updated", true);
        ret.put("size", prefs().getInt("size", OverlayPetService.DEFAULT_SIZE_DP));
        call.resolve(ret);
    }

    @PluginMethod
    public void stop(PluginCall call) {
        try {
            Intent intent = new Intent(getContext(), OverlayPetService.class);
            intent.setAction(OverlayPetService.ACTION_STOP);
            getContext().startService(intent);
            getContext().stopService(intent);
        } catch (Exception ignored) {}
        prefs().edit().putBoolean("running", false).apply();
        call.resolve(new JSObject().put("stopped", true));
    }
}
