/* The radio's screen converter: finds the rows that changed and packs just those into the panel's
 * 16-bit colour (white balance + the fixed 4x4 dither) - the same bytes radio/display.py's numpy
 * version makes, in one pass. display.py tries it out at start-up and only uses it if they match.
 *
 * Build for the Pi 3:  arm-linux-gnueabihf-gcc -O3 -march=armv7-a -mfpu=neon-vfpv4 -mfloat-abi=hard \
 *                          -shared -fPIC -o fastfb-armv7l.so fastfb.c
 */
#include <stdint.h>
#include <string.h>
#define W 480
#define H 320
static const uint8_t B4[4][4] = {{0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
static uint8_t RL[256], GL[256], BL[256];
/* red/blue: the white-balance tables. Values are capped so adding the dither can't pass 255 -
   anything at the cap already packs to full brightness, so the result is identical. */
void fastfb_init(const uint8_t *red, const uint8_t *blue) {
    for (int i = 0; i < 256; i++) {
        RL[i] = red[i] > 248 ? 248 : red[i];
        BL[i] = blue[i] > 248 ? 248 : blue[i];
        GL[i] = i > 252 ? 252 : i;
    }
}
/* cur/prev: 480x320 RGBX. out: what the panel holds (RGB565). changed[y]=1 for rows that differ there.
   Returns how many did. force=1 converts everything. */
int fastfb_diff(const uint8_t *cur, uint8_t *prev, uint16_t *out, uint8_t *changed, int force) {
    int n = 0;
    for (int y = 0; y < H; y++) {
        const uint8_t *c = cur + y * W * 4; uint8_t *p = prev + y * W * 4; uint16_t *o = out + y * W;
        changed[y] = 0;
        if (!force && !memcmp(c, p, W * 4)) continue;
        uint16_t line[W];
        const uint8_t *b = B4[y & 3];
        uint8_t d5[4], d6[4];
        for (int i = 0; i < 4; i++) { d5[i] = b[i] / 2; d6[i] = b[i] / 4; }
        for (int x = 0; x < W; x++) {
            const uint8_t *q = c + x * 4;
            unsigned r = RL[q[0]] + d5[x & 3], g = GL[q[1]] + d6[x & 3], bl = BL[q[2]] + d5[x & 3];
            line[x] = (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (bl >> 3));
        }
        memcpy(p, c, W * 4);
        if (force || memcmp(line, o, W * 2)) { memcpy(o, line, W * 2); changed[y] = 1; n++; }
    }
    return n;
}
