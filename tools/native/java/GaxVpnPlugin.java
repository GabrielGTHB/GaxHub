package com.gax.panel;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.VpnService;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.wireguard.android.backend.GoBackend;
import com.wireguard.android.backend.Tunnel;
import com.wireguard.config.Config;
import java.io.BufferedReader;
import java.io.StringReader;

/**
 * VPN WireGuard dentro de Gax (libreria oficial com.wireguard.android:tunnel).
 * Desde la pantalla:  Capacitor.Plugins.GaxVpn.prepare() / up({conf}) / down() / status() / forget()
 */
@CapacitorPlugin(name = "GaxVpn")
public class GaxVpnPlugin extends Plugin {
    private static final String PREFS = "gaxvpn";
    private static GoBackend backend;
    private static volatile boolean isUp = false;

    private static final Tunnel TUNNEL = new Tunnel() {
        @Override public String getName() { return "gax"; }
        @Override public void onStateChange(Tunnel.State s) { isUp = (s == Tunnel.State.UP); }
    };

    @Override
    public void load() {
        try {
            backend();
            // "VPN siempre activada" de Android: el sistema arranca el servicio y aqui levantamos el tunel guardado.
            GoBackend.setAlwaysOnCallback(() -> new Thread(() -> {
                try { bringUp(null); } catch (Throwable t) { /* sin VPN guardada */ }
            }).start());
        } catch (Throwable t) { /* la app abre igual */ }
    }

    private synchronized GoBackend backend() {
        if (backend == null) backend = new GoBackend(getContext().getApplicationContext());
        return backend;
    }

    private SharedPreferences prefs() {
        return getContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private void bringUp(String conf) throws Exception {
        if (conf == null || conf.isEmpty()) conf = prefs().getString("conf", "");
        if (conf.isEmpty()) throw new Exception("No hay una VPN guardada.");
        Config cfg = Config.parse(new BufferedReader(new StringReader(conf)));
        backend().setState(TUNNEL, Tunnel.State.UP, cfg);
    }

    private static String msg(Throwable t) {
        String m = t.getMessage();
        return (m != null && !m.isEmpty()) ? m : t.toString();
    }

    /** Pide a Android el permiso de VPN (sale un aviso del sistema, una sola vez). */
    @PluginMethod
    public void prepare(PluginCall call) {
        Intent i = VpnService.prepare(getContext());
        if (i == null) {
            JSObject r = new JSObject();
            r.put("granted", true);
            call.resolve(r);
            return;
        }
        startActivityForResult(call, i, "prepareResult");
    }

    @ActivityCallback
    private void prepareResult(PluginCall call, ActivityResult result) {
        if (call == null) return;
        JSObject r = new JSObject();
        r.put("granted", result.getResultCode() == Activity.RESULT_OK);
        call.resolve(r);
    }

    /** Enciende el tunel. Con {conf} lo guarda para reconectar solo; sin conf usa el guardado. */
    @PluginMethod
    public void up(PluginCall call) {
        final String conf = call.getString("conf");
        final boolean auto = call.getBoolean("auto", true);
        new Thread(() -> {
            try {
                bringUp(conf);
                if (conf != null && !conf.isEmpty())
                    prefs().edit().putString("conf", conf).putBoolean("auto", auto).apply();
                JSObject r = new JSObject();
                r.put("up", true);
                call.resolve(r);
            } catch (Throwable t) {
                call.reject(msg(t));
            }
        }).start();
    }

    @PluginMethod
    public void down(PluginCall call) {
        new Thread(() -> {
            try {
                backend().setState(TUNNEL, Tunnel.State.DOWN, null);
                prefs().edit().putBoolean("auto", false).apply();
                JSObject r = new JSObject();
                r.put("up", false);
                call.resolve(r);
            } catch (Throwable t) {
                call.reject(msg(t));
            }
        }).start();
    }

    @PluginMethod
    public void status(PluginCall call) {
        JSObject r = new JSObject();
        r.put("up", isUp);
        r.put("prepared", VpnService.prepare(getContext()) == null);
        r.put("saved", !prefs().getString("conf", "").isEmpty());
        r.put("auto", prefs().getBoolean("auto", false));
        call.resolve(r);
    }

    /** Borra la VPN guardada (clave privada incluida). */
    @PluginMethod
    public void forget(PluginCall call) {
        prefs().edit().clear().apply();
        call.resolve();
    }
}
