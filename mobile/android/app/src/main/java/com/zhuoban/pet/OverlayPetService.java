package com.zhuoban.pet;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.AssetManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Outline;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewOutlineProvider;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.core.app.NotificationCompat;

import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;

public class OverlayPetService extends Service {
    public static final String ACTION_START = "com.zhuoban.pet.PET_START";
    public static final String ACTION_UPDATE = "com.zhuoban.pet.PET_UPDATE";
    public static final String ACTION_STOP = "com.zhuoban.pet.PET_STOP";
    public static final String ACTION_APP_FOREGROUND = "com.zhuoban.pet.APP_FOREGROUND";
    public static final String ACTION_APP_BACKGROUND = "com.zhuoban.pet.APP_BACKGROUND";
    public static volatile boolean RUNNING = false;
    private static final String CHANNEL_ID = "zb_pet_overlay";
    private static final int NOTIFY_ID = 4101;
    public static final int DEFAULT_SIZE_DP = 96;
    public static final int MIN_SIZE_DP = 56;
    public static final int MAX_SIZE_DP = 150;
    private static final String[] FRAME_NAMES = {"front", "read", "think", "talk", "wave", "tea", "happy", "care", "curious", "serious", "write", "nap"};
    private static final long FRAME_INTERVAL_MS = 30000L;

    public static int clampSize(int v) {
        return Math.max(MIN_SIZE_DP, Math.min(MAX_SIZE_DP, v));
    }

    private WindowManager windowManager;
    private FrameLayout rootView;
    private ImageView petImage;
    private WindowManager.LayoutParams layoutParams;
    private SharedPreferences prefs;
    private Handler handler;
    private final List<Bitmap> frames = new ArrayList<>();
    private int frameIndex = 0;
    private String avatarId = "default";
    private int petSize;
    private int sizeDp = DEFAULT_SIZE_DP;

    private final Runnable frameTask = new Runnable() {
        @Override
        public void run() {
            cycleFrame();
            handler.postDelayed(this, FRAME_INTERVAL_MS);
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        prefs = getSharedPreferences("zb_pet", Context.MODE_PRIVATE);
        handler = new Handler(Looper.getMainLooper());
        windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
        sizeDp = clampSize(prefs.getInt("size", DEFAULT_SIZE_DP));
        petSize = dp(sizeDp);
        avatarId = prefs.getString("avatar", "default");
        createChannel();
        startForeground(NOTIFY_ID, buildNotification());
        RUNNING = true;
        prefs.edit().putBoolean("running", true).apply();
        if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(this)) {
            prefs.edit().putBoolean("running", false).apply();
            stopSelf();
            return;
        }
        buildOverlay();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null) {
            String action = intent.getAction();
            if (ACTION_STOP.equals(action)) {
                stopSelf();
                return START_NOT_STICKY;
            }
            if (ACTION_APP_FOREGROUND.equals(action) || ACTION_APP_BACKGROUND.equals(action)) {
                if (rootView != null) {
                    rootView.setVisibility(ACTION_APP_FOREGROUND.equals(action) ? View.GONE : View.VISIBLE);
                }
                return START_STICKY;
            }
            String newAvatar = intent.getStringExtra("avatar");
            if (newAvatar != null && !newAvatar.isEmpty() && !newAvatar.equals(avatarId)) {
                avatarId = newAvatar;
                prefs.edit().putString("avatar", avatarId).apply();
                loadFrames();
                frameIndex = 0;
                showFrame(0, false);
            }
            int newSize = intent.getIntExtra("size", -1);
            if (newSize > 0 && rootView != null) {
                applySize(clampSize(newSize));
            }
            if (intent.getBooleanExtra("foreground", false) && rootView != null) {
                rootView.setVisibility(View.GONE);
            }
        }
        return START_STICKY;
    }

    private void buildOverlay() {
        rootView = new FrameLayout(this);
        rootView.setClipChildren(false);
        petImage = new ImageView(this);
        petImage.setScaleType(ImageView.ScaleType.CENTER_CROP);
        petImage.setBackgroundColor(0x00000000);
        petImage.setClipToOutline(true);
        petImage.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View view, Outline outline) {
                outline.setOval(0, 0, view.getWidth(), view.getHeight());
            }
        });
        loadFrames();
        FrameLayout.LayoutParams imgLp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        rootView.addView(petImage, imgLp);

        TextView closeBtn = new TextView(this);
        closeBtn.setText("×");
        closeBtn.setTextColor(0xFFFFFFFF);
        closeBtn.setTextSize(13);
        closeBtn.setGravity(Gravity.CENTER);
        GradientDrawable bg = new GradientDrawable();
        bg.setShape(GradientDrawable.OVAL);
        bg.setColor(0xAA2B2620);
        closeBtn.setBackground(bg);
        FrameLayout.LayoutParams clp = new FrameLayout.LayoutParams(dp(21), dp(21));
        clp.gravity = Gravity.TOP | Gravity.END;
        clp.topMargin = dp(2);
        clp.rightMargin = dp(2);
        rootView.addView(closeBtn, clp);
        closeBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { stopSelf(); }
        });

        int type = (Build.VERSION.SDK_INT >= 26)
                ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        layoutParams = new WindowManager.LayoutParams(
                petSize,
                petSize,
                type,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED,
                PixelFormat.TRANSLUCENT
        );
        layoutParams.gravity = Gravity.TOP | Gravity.START;
        DisplayMetrics dm = getResources().getDisplayMetrics();
        int defX = Math.max(0, dm.widthPixels - petSize - dp(6));
        int defY = Math.max(dp(80), dm.heightPixels - petSize - dp(190));
        layoutParams.x = clamp(prefs.getInt("x", defX), 0, Math.max(0, dm.widthPixels - petSize));
        layoutParams.y = clamp(prefs.getInt("y", defY), 0, Math.max(0, dm.heightPixels - petSize));
        petImage.setOnTouchListener(new View.OnTouchListener() {
            private float downRawX, downRawY;
            private int downX, downY;
            private boolean moved;
            private boolean pinching;
            private float pinchStartDist;
            private int pinchStartSizeDp;

            @Override
            public boolean onTouch(View v, MotionEvent event) {
                switch (event.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        downRawX = event.getRawX();
                        downRawY = event.getRawY();
                        downX = layoutParams.x;
                        downY = layoutParams.y;
                        moved = false;
                        pinching = false;
                        return true;
                    case MotionEvent.ACTION_POINTER_DOWN:
                        if (event.getPointerCount() >= 2) {
                            pinching = true;
                            moved = true;
                            pinchStartDist = pointerDistance(event);
                            pinchStartSizeDp = sizeDp;
                        }
                        return true;
                    case MotionEvent.ACTION_MOVE: {
                        if (pinching && event.getPointerCount() >= 2) {
                            float dist = pointerDistance(event);
                            if (pinchStartDist > 1f && dist > 1f) {
                                int newDp = clampSize(Math.round(pinchStartSizeDp * (dist / pinchStartDist)));
                                if (newDp != sizeDp) applySize(newDp);
                            }
                            return true;
                        }
                        if (pinching) return true;
                        float dx = event.getRawX() - downRawX;
                        float dy = event.getRawY() - downRawY;
                        if (Math.abs(dx) + Math.abs(dy) > dp(6)) moved = true;
                        if (moved) {
                            DisplayMetrics dm = getResources().getDisplayMetrics();
                            layoutParams.x = clamp(downX + (int) dx, 0, Math.max(0, dm.widthPixels - petSize));
                            layoutParams.y = clamp(downY + (int) dy, 0, Math.max(0, dm.heightPixels - petSize));
                            try { windowManager.updateViewLayout(rootView, layoutParams); } catch (Exception ignored) {}
                        }
                        return true;
                    }
                    case MotionEvent.ACTION_POINTER_UP:
                        if (pinching) {
                            // 结束捏合手势，等待所有手指抬起
                            prefs.edit().putInt("size", sizeDp).putInt("x", layoutParams.x).putInt("y", layoutParams.y).apply();
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (pinching) {
                            pinching = false;
                            prefs.edit().putInt("size", sizeDp).putInt("x", layoutParams.x).putInt("y", layoutParams.y).apply();
                        } else if (!moved) {
                            openApp();
                        } else {
                            prefs.edit().putInt("x", layoutParams.x).putInt("y", layoutParams.y).putInt("size", sizeDp).apply();
                        }
                        return true;
                    case MotionEvent.ACTION_CANCEL:
                        pinching = false;
                        return true;
                }
                return false;
            }

            private float pointerDistance(MotionEvent e) {
                if (e.getPointerCount() < 2) return 0f;
                float dx = e.getX(0) - e.getX(1);
                float dy = e.getY(0) - e.getY(1);
                return (float) Math.sqrt(dx * dx + dy * dy);
            }
        });
        try {
            windowManager.addView(rootView, layoutParams);
        } catch (Exception e) {
            prefs.edit().putBoolean("running", false).apply();
            stopSelf();
            return;
        }
        showFrame(0, false);
        handler.postDelayed(frameTask, FRAME_INTERVAL_MS);
    }

    private void applySize(int newDp) {
        sizeDp = clampSize(newDp);
        petSize = dp(sizeDp);
        if (layoutParams == null || rootView == null) return;
        DisplayMetrics dm = getResources().getDisplayMetrics();
        layoutParams.width = petSize;
        layoutParams.height = petSize;
        layoutParams.x = clamp(layoutParams.x, 0, Math.max(0, dm.widthPixels - petSize));
        layoutParams.y = clamp(layoutParams.y, 0, Math.max(0, dm.heightPixels - petSize));
        try {
            windowManager.updateViewLayout(rootView, layoutParams);
            petImage.invalidateOutline();
            rootView.invalidate();
        } catch (Exception ignored) {}
        prefs.edit().putInt("size", sizeDp).putInt("x", layoutParams.x).putInt("y", layoutParams.y).apply();
    }

    private void loadFrames() {
        recycleFrames();
        AssetManager assets = getAssets();
        boolean isLocal = avatarId != null && avatarId.matches("local_[a-z0-9_]{1,40}");
        java.io.File dir = new java.io.File(new java.io.File(getFilesDir(), "avatars"), avatarId == null ? "default" : avatarId);
        if (isLocal) {
            // 用户自建角色：存在应用私有目录 files/avatars/<id>/<动作>.png
            for (String name : FRAME_NAMES) {
                Bitmap bmp = decodeFile(new java.io.File(dir, name + ".png"));
                if (bmp == null) bmp = decodeFile(new java.io.File(dir, name + ".webp"));
                if (bmp != null) frames.add(bmp);
            }
        } else {
            // 内置角色：如果用户在 App 里改过图，files/avatars/<id>/ 下有覆盖目录，优先读覆盖图；
            // 某帧没有覆盖就回退 assets 里的原图
            for (String name : FRAME_NAMES) {
                Bitmap bmp = decodeFile(new java.io.File(dir, name + ".png"));
                if (bmp == null) bmp = decodeFile(new java.io.File(dir, name + ".webp"));
                if (bmp == null) bmp = decodeAsset(assets, "public/avatars/" + avatarId + "/" + name + ".webp");
                if (bmp == null) bmp = decodeAsset(assets, "public/avatars/" + avatarId + "/" + name + ".png");
                if (bmp == null) bmp = decodeAsset(assets, "public/avatars/" + avatarId + "/" + name + ".jpg");
                if (bmp != null) frames.add(bmp);
            }
        }
        if (frames.isEmpty() && isLocal) {
            Bitmap bmp = decodeAsset(assets, "public/avatars/default/front.webp");
            if (bmp != null) frames.add(bmp);
        }
        if (frames.isEmpty()) {
            Bitmap bmp = decodeAsset(assets, "public/avatars/default/front.webp");
            if (bmp == null) {
                bmp = Bitmap.createBitmap(96, 96, Bitmap.Config.ARGB_8888);
                bmp.eraseColor(0xFF2F6F5E);
            }
            frames.add(bmp);
        }
    }

    private Bitmap decodeFile(java.io.File file) {
        if (file == null || !file.exists()) return null;
        return BitmapFactory.decodeFile(file.getAbsolutePath());
    }

    private Bitmap decodeAsset(AssetManager assets, String path) {
        try (InputStream is = assets.open(path)) {
            return BitmapFactory.decodeStream(is);
        } catch (Throwable e) {
            return null;
        }
    }

    private void recycleFrames() {
        // 先把 ImageView 与旧 bitmap 脱钩，避免下一帧绘制时 Canvas 用到已 recycle 的 bitmap（切换角色时曾崩溃）
        try {
            if (petImage != null) {
                petImage.animate().cancel();
                petImage.setImageDrawable(null);
                petImage.setAlpha(1f);
            }
        } catch (Throwable ignored) {}
        for (Bitmap b : frames) {
            try { if (b != null && !b.isRecycled()) b.recycle(); } catch (Throwable ignored) {}
        }
        frames.clear();
    }

    private void showFrame(int idx, boolean animate) {
        if (frames.isEmpty() || petImage == null) return;
        final Bitmap bmp = frames.get(Math.abs(idx) % frames.size());
        if (animate) {
            petImage.animate().alpha(0f).setDuration(420).withEndAction(new Runnable() {
                @Override public void run() {
                    petImage.setImageBitmap(bmp);
                    petImage.animate().alpha(1f).setDuration(520).start();
                }
            }).start();
        } else {
            petImage.setAlpha(1f);
            petImage.setImageBitmap(bmp);
        }
    }

    private void cycleFrame() {
        if (frames.size() <= 1) return;
        // 大部分时间停在正脸（front），偶尔换个表情后再回到正脸，避免像快速轮播
        if (frameIndex != 0) {
            frameIndex = 0;
        } else {
            int others = frames.size() - 1;
            if (others <= 0) return;
            frameIndex = 1 + (int) (Math.random() * others);
        }
        showFrame(frameIndex, true);
    }

    private void openApp() {
        try {
            Intent it = new Intent(this, MainActivity.class);
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
            startActivity(it);
        } catch (Exception ignored) {}
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "桌伴悬浮桌宠", NotificationManager.IMPORTANCE_LOW);
                ch.setDescription("悬浮在桌面上的桌伴头像");
                ch.setShowBadge(false);
                nm.createNotificationChannel(ch);
            }
        }
    }

    private Notification buildNotification() {
        Intent open = new Intent(this, MainActivity.class);
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        int piFlags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 23) piFlags |= PendingIntent.FLAG_IMMUTABLE;
        PendingIntent pi = PendingIntent.getActivity(this, 0, open, piFlags);
        NotificationCompat.Builder b = new NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_zhuoban)
                .setContentTitle("桌伴悬浮桌宠")
                .setContentText("点一下桌伴头像回到聊天")
                .setContentIntent(pi)
                .setOngoing(true)
                .setPriority(NotificationCompat.PRIORITY_LOW)
                .setShowWhen(false);
        return b.build();
    }

    @Override
    public void onDestroy() {
        try {
            if (handler != null) handler.removeCallbacksAndMessages(null);
            if (windowManager != null && rootView != null) {
                try { windowManager.removeViewImmediate(rootView); } catch (Throwable ignored) {
                    try { windowManager.removeView(rootView); } catch (Exception ignored2) {}
                }
            }
            recycleFrames();
            if (prefs != null) prefs.edit().putBoolean("running", false).apply();
            stopForeground(true);
        } catch (Exception ignored) {}
        RUNNING = false;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
    private int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }
}
