package com.zhuoban.pet;

import android.content.Intent;
import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(ZipVoicePlugin.class);
        registerPlugin(OverlayPetPlugin.class);
        registerPlugin(NetFetchPlugin.class);
        registerPlugin(LocalAvatarPlugin.class);
        super.onCreate(savedInstanceState);
    }

    private void notifyPetVisibility(boolean foreground) {
        try {
            if (!OverlayPetService.RUNNING) return;
            Intent i = new Intent(this, OverlayPetService.class);
            i.setAction(foreground ? OverlayPetService.ACTION_APP_FOREGROUND : OverlayPetService.ACTION_APP_BACKGROUND);
            startService(i);
        } catch (Exception ignored) {}
    }

    @Override
    public void onResume() {
        super.onResume();
        notifyPetVisibility(true);
    }

    @Override
    public void onPause() {
        notifyPetVisibility(false);
        super.onPause();
    }
}
