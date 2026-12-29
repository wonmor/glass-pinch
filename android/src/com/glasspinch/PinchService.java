package com.glasspinch;

import android.app.Notification;
import android.app.Service;
import android.content.Intent;
import android.graphics.ImageFormat;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.SurfaceTexture;
import android.graphics.YuvImage;
import android.hardware.Camera;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.util.Log;
import android.view.WindowManager;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.util.List;

/**
 * Sends camera pictures to the computer and draws the pointer it sends back.
 * The camera is only on while the computer is connected; when it leaves, the service stops.
 *
 * Socket: abstract "glasspinch", reached with adb forward.
 *   Glass to computer: 4-byte length, then a JPEG, repeated.
 *   Computer to Glass: "c x y state" (x and y from 0 to 1; state 0 open, 1 index pinch, 2 middle pinch) or "h" to hide.
 */
public class PinchService extends Service implements Camera.PreviewCallback {
    static final String TAG = "GlassPinch";
    static final String SOCKET = "glasspinch";
    static final int WANT_W = 640, QUALITY = 60;
    static final long CONNECT_MS = 20000;

    final Handler ui = new Handler(Looper.getMainLooper());
    final Object lock = new Object();
    LocalServerSocket server;
    volatile LocalSocket client;
    volatile boolean running;
    Camera cam;
    SurfaceTexture texture;
    int width, height;
    byte[] waiting;
    PointerView pointer;
    PowerManager.WakeLock wake;

    @Override
    public IBinder onBind(Intent i) { return null; }

    @Override
    public int onStartCommand(Intent it, int flags, int id) {
        if (it != null && "stop".equals(it.getStringExtra("cmd"))) {
            stopSelf();
        } else if (!running) {
            running = true;
            startForeground(1, new Notification.Builder(this).setContentTitle("Glass Pinch")
                    .setContentText("Camera is on for hand control")
                    .setSmallIcon(android.R.drawable.presence_video_online).setOngoing(true).build());
            wake = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(
                    PowerManager.SCREEN_DIM_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP, TAG);
            wake.acquire();
            addPointer();
            new Thread("socket") { public void run() { serve(); } }.start();
            ui.postDelayed(new Runnable() { public void run() { if (client == null) stopSelf(); } }, CONNECT_MS);
        }
        return START_NOT_STICKY;
    }

    void addPointer() {
        pointer = new PointerView(this);
        WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_SYSTEM_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED,
                PixelFormat.TRANSLUCENT);
        ((WindowManager) getSystemService(WINDOW_SERVICE)).addView(pointer, lp);
    }

    /** adb connects as shell or root. Turn away any other app, so none can watch the camera. */
    static boolean trusted(LocalSocket s) throws IOException {
        int uid = s.getPeerCredentials().getUid();
        return uid == 0 || uid == 2000;
    }

    void serve() {
        Thread sender = null;
        try {
            server = new LocalServerSocket(SOCKET);
            LocalSocket s = server.accept();
            while (!trusted(s)) { s.close(); s = server.accept(); }
            client = s;
            final DataOutputStream out = new DataOutputStream(s.getOutputStream());
            sender = new Thread("frames") { public void run() { send(out); } };
            sender.start();
            ui.post(new Runnable() { public void run() { startCamera(); } });
            BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), "US-ASCII"));
            for (String line; running && (line = in.readLine()) != null; ) command(line);
        } catch (IOException e) {
            if (running) Log.w(TAG, "connection ended: " + e);
        }
        ui.post(new Runnable() { public void run() { stopSelf(); } });
    }

    void command(String line) {
        final PointerView p = pointer;
        if (p == null) return;
        String[] a = line.split(" ");
        try {
            if (a[0].equals("c") && a.length == 4) p.show(Float.parseFloat(a[1]), Float.parseFloat(a[2]), Integer.parseInt(a[3]));
            else if (a[0].equals("h")) p.hide();
        } catch (NumberFormatException e) {
            Log.w(TAG, "bad command: " + line);
        }
    }

    void startCamera() {
        if (!running) return;
        try {
            cam = Camera.open();
            Camera.Parameters p = cam.getParameters();
            Camera.Size best = null;
            for (Camera.Size s : p.getSupportedPreviewSizes())
                if (best == null || Math.abs(s.width - WANT_W) < Math.abs(best.width - WANT_W)
                        || (s.width == best.width && s.height < best.height)) best = s;
            width = best.width;
            height = best.height;
            p.setPreviewSize(width, height);
            p.setPreviewFormat(ImageFormat.NV21);
            int[] range = null;
            List<int[]> ranges = p.getSupportedPreviewFpsRange();
            if (ranges != null)
                for (int[] r : ranges)
                    if (r[1] <= 30000 && (range == null || r[1] > range[1] || (r[1] == range[1] && r[0] < range[0]))) range = r;
            if (range != null) p.setPreviewFpsRange(range[0], range[1]);
            cam.setParameters(p);
            // Pictures go nowhere on screen, so whatever app is open keeps the display
            texture = new SurfaceTexture(10);
            cam.setPreviewTexture(texture);
            int size = width * height * 3 / 2;
            for (int i = 0; i < 3; i++) cam.addCallbackBuffer(new byte[size]);
            cam.setPreviewCallbackWithBuffer(this);
            cam.startPreview();
            Log.i(TAG, "camera " + width + "x" + height);
        } catch (Exception e) {
            Log.e(TAG, "camera failed", e);
            stopSelf();
        }
    }

    @Override
    public void onPreviewFrame(byte[] data, Camera c) {
        if (data == null) return;
        byte[] old;
        synchronized (lock) {
            // Keep only the newest picture, so a slow link never adds delay
            old = waiting;
            waiting = data;
            lock.notify();
        }
        if (old != null) c.addCallbackBuffer(old);
    }

    void send(DataOutputStream out) {
        ByteArrayOutputStream jpeg = new ByteArrayOutputStream(64 * 1024);
        try {
            while (running) {
                byte[] frame;
                synchronized (lock) {
                    while (waiting == null && running) lock.wait(500);
                    frame = waiting;
                    waiting = null;
                }
                if (frame == null) continue;
                jpeg.reset();
                new YuvImage(frame, ImageFormat.NV21, width, height, null).compressToJpeg(new Rect(0, 0, width, height), QUALITY, jpeg);
                final byte[] used = frame;
                ui.post(new Runnable() { public void run() { if (cam != null) cam.addCallbackBuffer(used); } });
                out.writeInt(jpeg.size());
                jpeg.writeTo(out);
                out.flush();
            }
        } catch (IOException e) {
            Log.i(TAG, "computer left");
        } catch (InterruptedException e) {
            // stopping
        }
        ui.post(new Runnable() { public void run() { stopSelf(); } });
    }

    @Override
    public void onDestroy() {
        running = false;
        ui.removeCallbacksAndMessages(null);
        if (cam != null) {
            cam.setPreviewCallbackWithBuffer(null);
            cam.stopPreview();
            cam.release();
            cam = null;
        }
        if (texture != null) texture.release();
        try {
            if (client != null) { client.shutdownInput(); client.shutdownOutput(); client.close(); }
        } catch (IOException e) { /* already closed */ }
        try {
            if (server != null) server.close();
        } catch (IOException e) { /* already closed */ }
        if (pointer != null) ((WindowManager) getSystemService(WINDOW_SERVICE)).removeView(pointer);
        pointer = null;
        if (wake != null && wake.isHeld()) wake.release();
        stopForeground(true);
        super.onDestroy();
        // accept() does not notice a closed socket on this Android version, so end the process
        android.os.Process.killProcess(android.os.Process.myPid());
    }
}
