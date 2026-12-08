package com.gax.panel;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(GaxVpnPlugin.class);
        super.onCreate(savedInstanceState);
        try { GaxNative.install(this); } catch (Throwable t) { /* si falla, la app abre igual */ }
    }
}
