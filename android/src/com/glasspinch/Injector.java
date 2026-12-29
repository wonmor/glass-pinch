package com.glasspinch;

import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;
import android.view.MotionEvent;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.Method;

/**
 * Turns pinches into touches and keys. Runs from adb with app_process, because only the shell user may do that:
 *   CLASSPATH=/data/app/com.glasspinch-1.apk app_process /system/bin com.glasspinch.Injector
 * Commands, one per line: "down|move|up touch|pad x y" in pixels, "key code", "cancel".
 * "touch" goes to whatever is at that place on screen. "pad" is the touchpad on the side of Glass.
 */
public class Injector {
    static final String SOCKET = "glasspinch-input";
    static Object manager;
    static Method inject;
    static long downTime;
    static int source;
    static float lastX, lastY;

    public static void main(String[] args) throws Exception {
        Class<?> c = Class.forName("android.hardware.input.InputManager");
        manager = c.getMethod("getInstance").invoke(null);
        inject = c.getMethod("injectInputEvent", InputEvent.class, int.class);
        LocalServerSocket server = new LocalServerSocket(SOCKET);
        System.out.println("ready");
        LocalSocket s = server.accept();
        while (!PinchService.trusted(s)) { s.close(); s = server.accept(); }
        try {
            BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), "US-ASCII"));
            for (String line; (line = in.readLine()) != null; ) {
                try {
                    command(line.split(" "));
                } catch (RuntimeException e) {
                    System.out.println("bad command: " + line);
                }
            }
        } finally {
            if (downTime != 0) motion(MotionEvent.ACTION_CANCEL, lastX, lastY);
        }
        System.exit(0);
    }

    static void command(String[] a) throws Exception {
        if (a[0].equals("key")) {
            int code = Integer.parseInt(a[1]);
            long now = SystemClock.uptimeMillis();
            for (int action : new int[] {KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP})
                send(new KeyEvent(now, now, action, code, 0, 0, KeyCharacterMap.VIRTUAL_KEYBOARD, 0, 0, InputDevice.SOURCE_KEYBOARD));
        } else if (a[0].equals("cancel")) {
            if (downTime != 0) motion(MotionEvent.ACTION_CANCEL, lastX, lastY);
        } else {
            float x = Float.parseFloat(a[2]), y = Float.parseFloat(a[3]);
            if (a[0].equals("down")) {
                if (downTime != 0) motion(MotionEvent.ACTION_CANCEL, lastX, lastY);
                source = a[1].equals("pad") ? InputDevice.SOURCE_TOUCHPAD : InputDevice.SOURCE_TOUCHSCREEN;
                downTime = SystemClock.uptimeMillis();
                motion(MotionEvent.ACTION_DOWN, x, y);
            } else if (downTime != 0) {
                motion(a[0].equals("up") ? MotionEvent.ACTION_UP : MotionEvent.ACTION_MOVE, x, y);
            }
        }
    }

    static void motion(int action, float x, float y) throws Exception {
        boolean end = action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL;
        MotionEvent e = MotionEvent.obtain(downTime, SystemClock.uptimeMillis(), action, x, y, end ? 0 : 1, 1, 0, 1, 1, 0, 0);
        e.setSource(source);
        lastX = x;
        lastY = y;
        if (end) downTime = 0;
        send(e);
        e.recycle();
    }

    static void send(InputEvent e) throws Exception {
        inject.invoke(manager, e, 0);
    }
}
