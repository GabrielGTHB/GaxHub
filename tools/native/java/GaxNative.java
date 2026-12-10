package com.gax.panel;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.provider.MediaStore;
import android.webkit.JavascriptInterface;
import com.getcapacitor.BridgeActivity;
import java.io.OutputStream;

/** Misma puente de siempre (saveFile / openWireGuard), para que la pantalla actual siga funcionando. */
public class GaxNative {
    private final Activity a;
    GaxNative(Activity a) { this.a = a; }

    public static void install(BridgeActivity act) {
        act.getBridge().getWebView().addJavascriptInterface(new GaxNative(act), "GaxNative");
    }

    @JavascriptInterface
    public String saveFile(String name, String text) {
        try {
            ContentResolver r = a.getContentResolver();
            ContentValues v = new ContentValues();
            v.put("_display_name", name);
            v.put("mime_type", "application/octet-stream");
            v.put("relative_path", "Download");
            Uri u = r.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            OutputStream o = r.openOutputStream(u);
            o.write(text.getBytes("UTF-8"));
            o.close();
            return "OK";
        } catch (Throwable t) { return t.toString(); }
    }

    @JavascriptInterface
    public boolean openWireGuard() {
        try {
            Intent i = new Intent("android.intent.action.MAIN");
            i.addCategory("android.intent.category.LAUNCHER");
            i.setClassName("com.wireguard.android", "com.wireguard.android.activity.MainActivity");
            a.startActivity(i);
            return true;
        } catch (Throwable t) { return false; }
    }
}
