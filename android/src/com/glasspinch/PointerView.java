package com.glasspinch;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

/** The floating pointer: a ring that closes into a dot while you pinch. */
class PointerView extends View {
    static final float OPEN = 13, CLOSED = 7;
    final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), ring = new Paint(Paint.ANTI_ALIAS_FLAG), edge = new Paint(Paint.ANTI_ALIAS_FLAG);
    float toX, toY, x, y, radius = OPEN, alpha;
    int state;
    boolean visible;

    PointerView(Context c) {
        super(c);
        ring.setStyle(Paint.Style.STROKE);
        ring.setStrokeWidth(2.5f);
        edge.setStyle(Paint.Style.STROKE);
        edge.setStrokeWidth(5);
    }

    void show(float nx, float ny, int newState) {
        toX = nx;
        toY = ny;
        state = newState;
        if (!visible) { x = nx; y = ny; }
        visible = true;
        postInvalidate();
    }

    void hide() {
        visible = false;
        postInvalidate();
    }

    @Override
    protected void onDraw(Canvas c) {
        // Glide between hand positions, which arrive more slowly than the display refreshes
        x += (toX - x) * 0.5f;
        y += (toY - y) * 0.5f;
        float wantRadius = state == 0 ? OPEN : CLOSED, wantAlpha = visible ? 1 : 0;
        radius += (wantRadius - radius) * 0.4f;
        alpha += (wantAlpha - alpha) * 0.3f;
        if (alpha > 0.02f) {
            int colour = state == 2 ? 0xFFB74D : state == 1 ? 0x4DA3FF : 0xFFFFFF;
            float px = x * getWidth(), py = y * getHeight();
            edge.setColor(((int) (alpha * 110) << 24));
            fill.setColor(((int) (alpha * (state == 0 ? 60 : 230)) << 24) | colour);
            ring.setColor(((int) (alpha * 255) << 24) | 0xFFFFFF);
            c.drawCircle(px, py, radius, edge);
            c.drawCircle(px, py, radius, fill);
            c.drawCircle(px, py, radius, ring);
        }
        if (Math.abs(toX - x) > 0.0005f || Math.abs(toY - y) > 0.0005f || Math.abs(wantRadius - radius) > 0.1f || Math.abs(wantAlpha - alpha) > 0.02f)
            postInvalidateOnAnimation();
    }
}
