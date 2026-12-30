package dev.naiwadiversity.client;

// Both the generated block models and the creative icons read this 8x8 face.
// Each digit selects a multiplier on the underlying material.
final class Face {
    static final int AIR_MAX_TONE = 3;
    // Faint shading multipliers: visible as a soft smile, still clearly the base material.
    static final int[] LIGHT = {168, 180, 194, 206, 218, 230};
    static final String[] PIXELS = {
        "........",
        "........",
        ".22..22.",
        ".33..33.",
        "........",
        ".2....2.",
        ".222222.",
        "..2222.."
    };

    static int shade(int color, int x, int y) {
        char pixel = PIXELS[y].charAt(x);
        if (pixel == '.') return color;
        int light = LIGHT[pixel - '0'];
        int r = (color >> 16 & 255) * light / 255;
        int g = (color >> 8 & 255) * light / 255;
        int b = (color & 255) * light / 255;
        return 0xff000000 | r << 16 | g << 8 | b;
    }
}
