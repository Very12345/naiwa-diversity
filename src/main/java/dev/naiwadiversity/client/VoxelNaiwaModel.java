package dev.naiwadiversity.client;

import dev.naiwadiversity.NaiwaEntity;
import dev.naiwadiversity.Variant;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import net.minecraft.resources.Identifier;
import net.minecraft.util.RandomSource;

/**
 * Smooth continuous lofted Naiwa mesh with dual-quaternion smooth skinning (DQS) and per-material
 * pixel-art UV textures plus curved pixel-art face overlay. Geometry & weights from tools/loft_model.py (LFT1).
 */
public final class VoxelNaiwaModel {
    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath("naiwadiversity", "textures/entity/naiwa_loft/stone.png");
    private static final Set<String> KNOWN_SKINS = new HashSet<>();

    private static final int K_BODY = 0, K_FACE = 1, K_SNOW = 2, K_GRASS = 3, K_LEAF = 4, K_EYE_OPEN = 5, K_EYE_SQUINT = 6;

    private static final int NV, NQ;
    private static final float[] VPOS, VNRM, VW;   // VW stride 8 weights per vertex
    private static final int[] QIDX;               // stride 4 vertex indices
    private static final byte[] QKIND;             // quad kind
    private static final float[] QUV;              // stride 8 (u_px, v_px) or face texel offsets
    private static final int BODY_VERTS;
    private static final float[] SMOKE_QUAD_CDF;   // area CDF over K_BODY quads
    private static final int[] SMOKE_BODY_QUADS;   // body quad indices for area sampling
    private static final int[] SMOKE_FIXED_VERTS;  // fixed body vertices for smoke envelope sample test

    static {
        for (Variant v : Variant.values()) KNOWN_SKINS.add(v.id);
        try (InputStream in = VoxelNaiwaModel.class.getResourceAsStream("/assets/naiwadiversity/model/loft_naiwa.bin")) {
            if (in == null) throw new IllegalStateException("missing loft_naiwa.bin");
            ByteBuffer buf = ByteBuffer.wrap(in.readAllBytes()).order(ByteOrder.LITTLE_ENDIAN);
            if (buf.get() != 'L' || buf.get() != 'F' || buf.get() != 'T' || buf.get() != '1')
                throw new IllegalStateException("bad loft_naiwa.bin magic");
            int nv = buf.getInt(), nq = buf.getInt();
            NV = nv; NQ = nq;
            float[] vp = new float[nv * 3], vn = new float[nv * 3], w = new float[nv * 8];
            for (int i = 0; i < nv; i++) {
                for (int k = 0; k < 6; k++) {
                    float val = buf.getFloat();
                    if (k < 3) vp[i * 3 + k] = val; else vn[i * 3 + (k - 3)] = val;
                }
                for (int k = 0; k < 8; k++) w[i * 8 + k] = (buf.get() & 255) / 255.0f;
                buf.position(buf.position() + 4);
            }
            VPOS = vp; VNRM = vn; VW = w;
            int[] qi = new int[nq * 4];
            byte[] qk = new byte[nq];
            float[] quv = new float[nq * 8];
            int minNonBodyVert = nv;
            int bodyQCount = 0;
            for (int q = 0; q < nq; q++) {
                for (int k = 0; k < 4; k++) qi[q * 4 + k] = buf.getInt();
                qk[q] = buf.get();
                buf.position(buf.position() + 3);
                for (int k = 0; k < 8; k++) quv[q * 8 + k] = buf.getFloat();
                if (qk[q] == K_BODY) bodyQCount++;
                else {
                    for (int k = 0; k < 4; k++) minNonBodyVert = Math.min(minNonBodyVert, qi[q * 4 + k]);
                }
            }
            QIDX = qi; QKIND = qk; QUV = quv;
            BODY_VERTS = minNonBodyVert;

            int[] bq = new int[bodyQCount];
            float[] cdf = new float[bodyQCount];
            int bi = 0;
            float acc = 0f;
            for (int q = 0; q < nq; q++) {
                if (qk[q] != K_BODY) continue;
                bq[bi++] = q;
                int b = q * 4;
                float ax = vp[QIDX[q * 4 + 1] * 3] - vp[QIDX[q * 4] * 3];
                float ay = vp[QIDX[q * 4 + 1] * 3 + 1] - vp[QIDX[q * 4] * 3 + 1];
                float az = vp[QIDX[q * 4 + 1] * 3 + 2] - vp[QIDX[q * 4] * 3 + 2];
                float cx = vp[QIDX[q * 4 + 3] * 3] - vp[QIDX[q * 4] * 3];
                float cy = vp[QIDX[q * 4 + 3] * 3 + 1] - vp[QIDX[q * 4] * 3 + 1];
                float cz = vp[QIDX[q * 4 + 3] * 3 + 2] - vp[QIDX[q * 4] * 3 + 2];
                float nx = ay * cz - az * cy, ny = az * cx - ax * cz, nz = ax * cy - ay * cx;
                acc += (float) Math.sqrt(nx * nx + ny * ny + nz * nz);
                cdf[bi - 1] = acc;
            }
            SMOKE_BODY_QUADS = bq; SMOKE_QUAD_CDF = cdf;
            int cnt = 0;
            for (int i = 0; i < BODY_VERTS; i += 3) cnt++;
            int[] fv = new int[cnt];
            for (int i = 0, j = 0; i < BODY_VERTS; i += 3) fv[j++] = i;
            SMOKE_FIXED_VERTS = fv;
        } catch (Exception e) {
            throw new IllegalStateException("Failed to load loft_naiwa.bin", e);
        }
    }

    private VoxelNaiwaModel() {}

    public static Identifier textureForSkin(String skin) {
        String sk = (skin == null || skin.isEmpty() || !KNOWN_SKINS.contains(skin)) ? "stone" : skin;
        return Identifier.fromNamespaceAndPath("naiwadiversity", "textures/entity/naiwa_loft/" + sk + ".png");
    }

    public static final class MeshBuffer {
        public static final int STRIDE = 8;
        public float[] verts;
        public int[] colors;
        public int vertexCount;
        float[] skinP, skinN;

        public MeshBuffer(int initialQuadCapacity) {
            verts = new float[initialQuadCapacity * 4 * STRIDE];
            colors = new int[initialQuadCapacity * 4];
        }

        public void reset() { vertexCount = 0; }
        public int quadCount() { return vertexCount / 4; }

        private void ensure(int extraVerts) {
            if (vertexCount + extraVerts <= colors.length) return;
            int cap = Math.max(colors.length * 2, vertexCount + extraVerts);
            verts = Arrays.copyOf(verts, cap * STRIDE);
            colors = Arrays.copyOf(colors, cap);
        }

        private void writeVert(int idx, float[] p, float[] n, float u, float v, int argb) {
            int b = idx * STRIDE;
            verts[b] = p[0]; verts[b + 1] = p[1]; verts[b + 2] = p[2];
            verts[b + 3] = n[0]; verts[b + 4] = n[1]; verts[b + 5] = n[2];
            verts[b + 6] = u; verts[b + 7] = v;
            colors[idx] = argb;
        }

        private void rawQuad(float[] p0, float[] n0, float u0, float v0,
                             float[] p1, float[] n1, float u1, float v1,
                             float[] p2, float[] n2, float u2, float v2,
                             float[] p3, float[] n3, float u3, float v3, int[] cs) {
            ensure(4);
            float ax = p1[0] - p0[0], ay = p1[1] - p0[1], az = p1[2] - p0[2];
            float bx = p2[0] - p0[0], by = p2[1] - p0[1], bz = p2[2] - p0[2];
            float cx = ay * bz - az * by, cy = az * bx - ax * bz, cz = ax * by - ay * bx;
            float nx = n0[0] + n1[0] + n2[0] + n3[0], ny = n0[1] + n1[1] + n2[1] + n3[1], nz = n0[2] + n1[2] + n2[2] + n3[2];
            boolean flip = cx * nx + cy * ny + cz * nz < 0f;
            int base = vertexCount;
            if (!flip) {
                writeVert(base, p0, n0, u0, v0, cs[0]);
                writeVert(base + 1, p1, n1, u1, v1, cs[1]);
                writeVert(base + 2, p2, n2, u2, v2, cs[2]);
                writeVert(base + 3, p3, n3, u3, v3, cs[3]);
            } else {
                writeVert(base, p0, n0, u0, v0, cs[0]);
                writeVert(base + 1, p3, n3, u3, v3, cs[3]);
                writeVert(base + 2, p2, n2, u2, v2, cs[2]);
                writeVert(base + 3, p1, n1, u1, v1, cs[1]);
            }
            vertexCount += 4;
        }

        public void quadN(float[][] p, float[][] n, float[] u, float[] v, int[] c) {
            float ax = p[1][0] - p[0][0], ay = p[1][1] - p[0][1], az = p[1][2] - p[0][2];
            float bx = p[2][0] - p[0][0], by = p[2][1] - p[0][1], bz = p[2][2] - p[0][2];
            float dx = p[3][0] - p[0][0], dy = p[3][1] - p[0][1], dz = p[3][2] - p[0][2];
            float n1x = ay * bz - az * by, n1y = az * bx - ax * bz, n1z = ax * by - ay * bx;
            float n2x = by * dz - bz * dy, n2y = bz * dx - bx * dz, n2z = bx * dy - by * dx;
            if (n1x * n2x + n1y * n2y + n1z * n2z < 0f) {
                // Rare non-convex blended quad: emit two clean triangles as degenerate quads so no hole is culled.
                rawQuad(p[0], n[0], u[0], v[0], p[1], n[1], u[1], v[1], p[2], n[2], u[2], v[2], p[2], n[2], u[2], v[2], c);
                rawQuad(p[0], n[0], u[0], v[0], p[2], n[2], u[2], v[2], p[3], n[3], u[3], v[3], p[3], n[3], u[3], v[3], c);
            } else {
                rawQuad(p[0], n[0], u[0], v[0], p[1], n[1], u[1], v[1], p[2], n[2], u[2], v[2], p[3], n[3], u[3], v[3], c);
            }
        }
    }

    private static float[] mTrans(float x, float y, float z) {
        float[] m = new float[16];
        m[0] = m[5] = m[10] = m[15] = 1f;
        m[3] = x; m[7] = y; m[11] = z;
        return m;
    }

    private static float[] mRotX(float a) {
        float c = (float) Math.cos(a), s = (float) Math.sin(a);
        return new float[]{1, 0, 0, 0, 0, c, -s, 0, 0, s, c, 0, 0, 0, 0, 1};
    }

    private static float[] mRotY(float a) {
        float c = (float) Math.cos(a), s = (float) Math.sin(a);
        return new float[]{c, 0, s, 0, 0, 1, 0, 0, -s, 0, c, 0, 0, 0, 0, 1};
    }

    private static float[] mRotZ(float a) {
        float c = (float) Math.cos(a), s = (float) Math.sin(a);
        return new float[]{c, -s, 0, 0, s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
    }

    private static float[] mMul(float[] a, float[] b) {
        float[] out = new float[16];
        for (int r = 0; r < 4; r++)
            for (int c = 0; c < 4; c++)
                out[r * 4 + c] = a[r * 4] * b[c] + a[r * 4 + 1] * b[4 + c] + a[r * 4 + 2] * b[8 + c] + a[r * 4 + 3] * b[12 + c];
        return out;
    }

    private static float[] mat4From3x3(float[] r) {
        return new float[]{r[0], r[1], r[2], 0, r[3], r[4], r[5], 0, r[6], r[7], r[8], 0, 0, 0, 0, 1};
    }

    /** Orthonormal right-handed 3x3 rotation matrix: -Y = normalize(d), +Z = hint ortho to Y, +X = Y x Z. */
    private static float[] frameFromDownAndHint(float dx, float dy, float dz, float hx, float hy, float hz) {
        float dl = (float) Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dl < 1e-9f) { dx = 0f; dy = -1f; dz = 0f; dl = 1f; }
        float yx = -dx / dl, yy = -dy / dl, yz = -dz / dl;
        float dot = hx * yx + hy * yy + hz * yz;
        float zx = hx - dot * yx, zy = hy - dot * yy, zz = hz - dot * yz;
        float zl = (float) Math.sqrt(zx * zx + zy * zy + zz * zz);
        if (zl < 1e-6f) {
            float fx = Math.abs(yz) < 0.9f ? 0f : 1f;
            float fy = 0f;
            float fz = Math.abs(yz) < 0.9f ? -1f : 0f;
            float fd = fx * yx + fy * yy + fz * yz;
            zx = fx - fd * yx; zy = fy - fd * yy; zz = fz - fd * yz;
            zl = (float) Math.sqrt(zx * zx + zy * zy + zz * zz);
            if (zl < 1e-9f) zl = 1f;
        }
        zx /= zl; zy /= zl; zz /= zl;
        float xx = yy * zz - yz * zy;
        float xy = yz * zx - yx * zz;
        float xz = yx * zy - yy * zx;
        float xl = (float) Math.sqrt(xx * xx + xy * xy + xz * xz);
        if (xl < 1e-9f) xl = 1f;
        xx /= xl; xy /= xl; xz /= xl;
        return new float[]{xx, yx, zx, xy, yy, zy, xz, yz, zz};
    }

    private static float clampf(float v, float lo, float hi) { return Math.max(lo, Math.min(hi, v)); }
    private static float lerp(float a, float b, float t) { return a + (b - a) * t; }
    private static float smoothstep(float a, float b, float x) {
        float t = clampf((x - a) / (b - a), 0f, 1f);
        return t * t * (3f - 2f * t);
    }

    /** {mU, mF} in model space matching Python loft_model._ik_bones / arm_bones. */
    private static float[][] armBones(float side, float wHead, float wLeap, float gather) {
        float wB = Math.max(0f, 1f - wHead - wLeap);
        float[] hb = LoftNaiwaSpec.POSE_H_BELLY, hh = LoftNaiwaSpec.POSE_H_HEAD, hl = LoftNaiwaSpec.POSE_H_LEAP;
        float[] ib = LoftNaiwaSpec.POSE_HINT_BELLY, ih = LoftNaiwaSpec.POSE_HINT_HEAD, il = LoftNaiwaSpec.POSE_HINT_LEAP;
        float[] pb = LoftNaiwaSpec.POSE_PALM_BELLY, ph = LoftNaiwaSpec.POSE_PALM_HEAD, pl = LoftNaiwaSpec.POSE_PALM_LEAP;
        float htx = (wB * hb[0] + wHead * hh[0] + wLeap * hl[0]) * (1f - 0.08f * gather * wB);
        float hty = (wB * hb[1] + wHead * hh[1] + wLeap * hl[1]) - 0.025f * gather * wB;
        float htz = (wB * hb[2] + wHead * hh[2] + wLeap * hl[2]) + 0.050f * gather * wB;
        float hintx = (wB * ib[0] + wHead * ih[0] + wLeap * il[0]) + 0.35f * gather * wB;
        float hinty = wB * ib[1] + wHead * ih[1] + wLeap * il[1];
        float hintz = (wB * ib[2] + wHead * ih[2] + wLeap * il[2]) + 0.15f * gather * wB;
        float palmx = wB * pb[0] + wHead * ph[0] + wLeap * pl[0];
        float palmy = wB * pb[1] + wHead * ph[1] + wLeap * pl[1];
        float palmz = wB * pb[2] + wHead * ph[2] + wLeap * pl[2];
        return ikBones(side, htx, hty, htz, hintx, hinty, hintz, palmx, palmy, palmz);
    }

    /** 3x3 row-major Rodrigues rotation taking unit direction a to unit direction b. */
    private static float[] rotationBetween(float ax, float ay, float az, float bx, float by, float bz) {
        float la = (float) Math.sqrt(ax * ax + ay * ay + az * az);
        if (la < 1e-9f) la = 1f;
        ax /= la; ay /= la; az /= la;
        float lb = (float) Math.sqrt(bx * bx + by * by + bz * bz);
        if (lb < 1e-9f) lb = 1f;
        bx /= lb; by /= lb; bz /= lb;
        float vx = ay * bz - az * by, vy = az * bx - ax * bz, vz = ax * by - ay * bx;
        float c = ax * bx + ay * by + az * bz;
        if (c < -0.99999f) return new float[]{1, 0, 0, 0, -1, 0, 0, 0, -1};
        float[] k = {0f, -vz, vy, vz, 0f, -vx, -vy, vx, 0f};
        float[] kk = new float[9];
        for (int r = 0; r < 3; r++)
            for (int col = 0; col < 3; col++)
                kk[r * 3 + col] = k[r * 3] * k[col] + k[r * 3 + 1] * k[3 + col] + k[r * 3 + 2] * k[6 + col];
        float s = 1f / (1f + c);
        float[] res = new float[9];
        for (int i = 0; i < 9; i++) res[i] = (i % 4 == 0 ? 1f : 0f) + k[i] + kk[i] * s;
        return res;
    }

    private static float[][] ikBones(float side, float tx, float ty, float tz,
                                     float hnx, float hny, float hnz,
                                     float pnx, float pny, float pnz) {
        float l1 = LoftNaiwaSpec.ARM_L1, l2 = LoftNaiwaSpec.ARM_L2;
        float sx = side * LoftNaiwaSpec.SHOULDER_X, sy = LoftNaiwaSpec.SHOULDER_Y, sz = LoftNaiwaSpec.SHOULDER_Z;
        float htx = side * tx, hty = ty, htz = tz;
        float dx = htx - sx, dy = hty - sy, dz = htz - sz;
        float dist = (float) Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 1e-6f) { dx = 0f; dy = -1f; dz = 0f; dist = 1f; }
        float dc = Math.min(Math.max(dist, Math.abs(l1 - l2) + 0.01f), l1 + l2 - 0.005f);
        float dirx = dx / dist, diry = dy / dist, dirz = dz / dist;
        float etx = sx + dirx * dc, ety = sy + diry * dc, etz = sz + dirz * dc;
        float cosA = clampf((l1 * l1 + dc * dc - l2 * l2) / (2f * l1 * dc), -1f, 1f);
        float proj = l1 * cosA, hh = l1 * (float) Math.sqrt(Math.max(0f, 1f - cosA * cosA));
        float hintX = side * hnx, hintY = hny, hintZ = hnz;
        float dot = hintX * dirx + hintY * diry + hintZ * dirz;
        float px = hintX - dot * dirx, py = hintY - dot * diry, pz = hintZ - dot * dirz;
        float pn = (float) Math.sqrt(px * px + py * py + pz * pz);
        if (pn > 1e-6f) { px /= pn; py /= pn; pz /= pn; } else { px = side; py = 0f; pz = 0f; }
        float ex = sx + dirx * proj + px * hh, ey = sy + diry * proj + py * hh, ez = sz + dirz * proj + pz * hh;

        float[] rF = frameFromDownAndHint(etx - ex, ety - ey, etz - ez, side * pnx, pny, pnz);
        // Split pronation/supination twist evenly between shoulder and elbow (exact mirror of Python loft_model._ik_bones)
        float[] rSwing = rotationBetween(side, 0f, 0f, ex - sx, ey - sy, ez - sz);
        // r_u_bind col 2 is (0, -1, 0), so z_swing = rSwing * (0, -1, 0) = (-rSwing[1], -rSwing[4], -rSwing[7])
        float zsx = -rSwing[1], zsy = -rSwing[4], zsz = -rSwing[7];
        float zmx = zsx + rF[2], zmy = zsy + rF[5], zmz = zsz + rF[8];
        if (zmx * zmx + zmy * zmy + zmz * zmz < 1e-8f) { zmx = zsx; zmy = zsy; zmz = zsz; }
        float[] rU = frameFromDownAndHint(ex - sx, ey - sy, ez - sz, zmx, zmy, zmz);
        float[] mU = mMul(mTrans(sx, sy, sz), mat4From3x3(rU));
        float[] mF = mMul(mTrans(ex, ey, ez), mat4From3x3(rF));
        return new float[][]{mU, mF};
    }

    private static float[] matToQuat(float[] m) {
        float r00 = m[0], r01 = m[1], r02 = m[2];
        float r10 = m[4], r11 = m[5], r12 = m[6];
        float r20 = m[8], r21 = m[9], r22 = m[10];
        float tr = r00 + r11 + r22;
        float w, x, y, z, s;
        if (tr > 0f) {
            s = (float) Math.sqrt(tr + 1f) * 2f;
            w = 0.25f * s; x = (r21 - r12) / s; y = (r02 - r20) / s; z = (r10 - r01) / s;
        } else if (r00 > r11 && r00 > r22) {
            s = (float) Math.sqrt(1f + r00 - r11 - r22) * 2f;
            w = (r21 - r12) / s; x = 0.25f * s; y = (r01 + r10) / s; z = (r02 + r20) / s;
        } else if (r11 > r22) {
            s = (float) Math.sqrt(1f + r11 - r00 - r22) * 2f;
            w = (r02 - r20) / s; x = (r01 + r10) / s; y = 0.25f * s; z = (r12 + r21) / s;
        } else {
            s = (float) Math.sqrt(1f + r22 - r00 - r11) * 2f;
            w = (r10 - r01) / s; x = (r02 + r20) / s; y = (r12 + r21) / s; z = 0.25f * s;
        }
        float n = (float) Math.sqrt(w * w + x * x + y * y + z * z);
        if (n < 1e-12f) n = 1f;
        return new float[]{w / n, x / n, y / n, z / n};
    }

    private static float[] quatMul(float[] a, float[] b) {
        float aw = a[0], ax = a[1], ay = a[2], az = a[3];
        float bw = b[0], bx = b[1], by = b[2], bz = b[3];
        return new float[]{
            aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw
        };
    }

    private static float[] matToDquat(float[] m) {
        float[] qr = matToQuat(m);
        float[] qt = {0f, m[3], m[7], m[11]};
        float[] qd = quatMul(qt, qr);
        float[] out = new float[8];
        System.arraycopy(qr, 0, out, 0, 4);
        for (int i = 0; i < 4; i++) out[4 + i] = 0.5f * qd[i];
        return out;
    }

    private static float[][] boneMatrices(Pose p) {
        float hipY = 0.62f - p.crouch;
        float[] B = mMul(mMul(mMul(mMul(mTrans(0, hipY, 0), mRotX(p.bodyPitch)), mRotY(p.bodyYaw)), mRotZ(p.bodyRoll)), mTrans(0, -0.62f, 0));
        float[] neck = LoftNaiwaSpec.NECK_PIVOT;
        float[] Hl = mMul(mMul(mMul(mMul(mTrans(neck[0], neck[1], neck[2]), mRotX(p.headPitch)), mRotY(-p.headYaw)), mRotZ(p.headRoll)), mTrans(-neck[0], -neck[1], -neck[2]));
        float[] H = mMul(B, Hl);
        float[][] armL = armBones(-1f, p.wHead, p.wLeap, p.gather);
        float[][] armR = armBones(1f, p.wHead, p.wLeap, p.gather);
        float[] lpx = {-LoftNaiwaSpec.LEG_X, LoftNaiwaSpec.LEG_X};
        float lie = smoothstep(-0.65f, -1.25f, p.bodyPitch);
        float[][] mats = new float[8][];
        mats[0] = B; mats[1] = H;
        mats[2] = mMul(mMul(B, armL[0]), LoftNaiwaSpec.INV_MU_L);
        mats[3] = mMul(mMul(B, armR[0]), LoftNaiwaSpec.INV_MU_R);
        mats[4] = mMul(mMul(B, armL[1]), LoftNaiwaSpec.INV_MF_L);
        mats[5] = mMul(mMul(B, armR[1]), LoftNaiwaSpec.INV_MF_R);
        for (int i = 0; i < 2; i++) {
            float phase = i == 0 ? 0f : (float) Math.PI;
            float ang = (float) Math.sin(p.walkPos * 0.6662f + phase) * 0.5f * p.walkSpeed - lie * 1.25f;
            float lx = lpx[i];
            mats[6 + i] = mMul(mTrans(lx, 0.5f, 0f), mMul(mRotX(ang), mTrans(-lx, -0.5f, 0f)));
        }
        return mats;
    }

    /** Skins all vertices with DQS into outP (N*3) and outN (N*3), shifting ground so global minY = 0. */
    private static void skinAll(Pose p, float[] outP, float[] outN) {
        float[][] mats = boneMatrices(p);
        float[][] dqs = new float[8][];
        for (int b = 0; b < 8; b++) dqs[b] = matToDquat(mats[b]);
        float minY = Float.POSITIVE_INFINITY;
        for (int i = 0; i < NV; i++) {
            int wb = i * 8;
            int refB = 0;
            float bestW = -1f;
            for (int b = 0; b < 8; b++) {
                float w = VW[wb + b];
                if (w > bestW) { bestW = w; refB = b; }
            }
            float[] qrRef = dqs[refB];
            float rw = 0f, rx = 0f, ry = 0f, rz = 0f, dw = 0f, dx = 0f, dy = 0f, dz = 0f;
            for (int b = 0; b < 8; b++) {
                float w = VW[wb + b];
                if (w <= 0f) continue;
                float[] qb = dqs[b];
                float dot = qb[0] * qrRef[0] + qb[1] * qrRef[1] + qb[2] * qrRef[2] + qb[3] * qrRef[3];
                float s = dot < 0f ? -w : w;
                rw += s * qb[0]; rx += s * qb[1]; ry += s * qb[2]; rz += s * qb[3];
                dw += s * qb[4]; dx += s * qb[5]; dy += s * qb[6]; dz += s * qb[7];
            }
            float nrm = (float) Math.sqrt(rw * rw + rx * rx + ry * ry + rz * rz);
            if (nrm < 1e-12f) nrm = 1f;
            rw /= nrm; rx /= nrm; ry /= nrm; rz /= nrm;
            dw /= nrm; dx /= nrm; dy /= nrm; dz /= nrm;

            float px = VPOS[i * 3], py = VPOS[i * 3 + 1], pz = VPOS[i * 3 + 2];
            // rot(qr, p) = p + 2*u x (u x p + s*p)
            float ux = rx, uy = ry, uz = rz, s = rw;
            float upx = (uy * pz - uz * py) + s * px;
            float upy = (uz * px - ux * pz) + s * py;
            float upz = (ux * py - uy * px) + s * pz;
            float cx1 = uy * upz - uz * upy, cy1 = uz * upx - ux * upz, cz1 = ux * upy - uy * upx;
            // Translation = 2*(qd * conj(qr)).xyz
            float aw = dw, ax = dx, ay = dy, az = dz;
            float bw = rw, bx = -rx, by = -ry, bz = -rz;
            float tx = aw * bx + ax * bw + ay * bz - az * by;
            float ty = aw * by - ax * bz + ay * bw + az * bx;
            float tz = aw * bz + ax * by - ay * bx + az * bw;

            float ox = px + 2f * cx1 + 2f * tx;
            float oy = py + 2f * cy1 + 2f * ty;
            float oz = pz + 2f * cz1 + 2f * tz;
            outP[i * 3] = ox; outP[i * 3 + 1] = oy; outP[i * 3 + 2] = oz;
            minY = Math.min(minY, oy);

            float nx = VNRM[i * 3], ny = VNRM[i * 3 + 1], nz = VNRM[i * 3 + 2];
            float unx = (uy * nz - uz * ny) + s * nx;
            float uny = (uz * nx - ux * nz) + s * ny;
            float unz = (ux * ny - uy * nx) + s * nz;
            float nnx = nx + 2f * (uy * unz - uz * uny);
            float nny = ny + 2f * (uz * unx - ux * unz);
            float nnz = nz + 2f * (ux * uny - uy * unx);
            float nl = (float) Math.sqrt(nnx * nnx + nny * nny + nnz * nnz);
            if (nl < 1e-12f) nl = 1f;
            outN[i * 3] = nnx / nl; outN[i * 3 + 1] = nny / nl; outN[i * 3 + 2] = nnz / nl;
        }
        for (int i = 0; i < NV; i++) outP[i * 3 + 1] -= minY;
    }

    private static final class Pose {
        float bodyPitch, bodyYaw, bodyRoll, headPitch, headYaw, headRoll;
        float crouch, amp, wHead, wLeap, gather, walkPos, walkSpeed;
        int faceMode;
        boolean blink;
    }

    private static Pose samplePose(float t) {
        Pose p = new Pose();
        float[][] k = VoxelNaiwaSpec.KEYFRAMES;
        if (t <= k[0][0]) {
            p.bodyPitch = k[0][1]; p.headPitch = k[0][2]; p.amp = k[0][3]; p.crouch = k[0][4];
            p.wHead = k[0][5]; p.wLeap = k[0][6]; p.gather = k[0][7]; p.faceMode = (int) k[0][8];
            return p;
        }
        for (int i = 0; i < k.length - 1; i++) {
            float[] a = k[i], b = k[i + 1];
            if (t <= b[0]) {
                float u = clampf((t - a[0]) / (b[0] - a[0]), 0f, 1f);
                float s = u * u * (3f - 2f * u);
                p.bodyPitch = lerp(a[1], b[1], s); p.headPitch = lerp(a[2], b[2], s);
                p.amp = lerp(a[3], b[3], s); p.crouch = lerp(a[4], b[4], s);
                p.wHead = lerp(a[5], b[5], s); p.wLeap = lerp(a[6], b[6], s); p.gather = lerp(a[7], b[7], s);
                p.faceMode = (int) (u >= 0.5f ? b[8] : a[8]);
                return p;
            }
        }
        float[] last = k[k.length - 1];
        p.bodyPitch = last[1]; p.headPitch = last[2]; p.amp = last[3]; p.crouch = last[4];
        p.wHead = last[5]; p.wLeap = last[6]; p.gather = last[7]; p.faceMode = (int) last[8];
        return p;
    }

    private static Pose makePose(int behaviour, float lt, float age, float yRot, float xRot, float walkPos, float walkSpeed, boolean smoke) {
        Pose p = new Pose();
        if (smoke) {
            Pose k = samplePose(10f + (lt % 202f));
            p.bodyPitch = k.bodyPitch * 0.85f; p.headPitch = k.headPitch * 0.85f; p.crouch = k.crouch * 0.7f;
            p.wHead = k.wHead; p.wLeap = k.wLeap; p.gather = k.gather; p.faceMode = k.faceMode;
            return p;
        }
        if (behaviour == NaiwaEntity.LEAP) {
            float air = (float) Math.sin(clampf(lt / NaiwaEntity.LEAP_TICKS, 0f, 1f) * Math.PI);
            p.headPitch = -0.22f * air; p.wLeap = 1f; p.faceMode = 2;
            return p;
        }
        if (behaviour == NaiwaEntity.LAUGH) {
            Pose k = samplePose(lt);
            float jig = (float) Math.sin(lt * 1.25f);
            p.bodyPitch = k.bodyPitch + 0.02f * k.amp * jig;
            p.headPitch = k.headPitch - 0.025f * k.amp * jig;
            p.headRoll = 0.03f * (float) Math.sin(lt * 0.23f);
            p.crouch = k.crouch; p.amp = k.amp;
            p.wHead = k.wHead; p.wLeap = k.wLeap; p.gather = k.gather; p.faceMode = k.faceMode;
            return p;
        }
        p.headPitch = xRot * 0.0174533f * 0.8f + (float) Math.sin(age * 0.14f) * 0.04f;
        p.headYaw = clampf(yRot * 0.0174533f, -0.6f, 0.6f);
        p.walkPos = walkPos; p.walkSpeed = Math.min(walkSpeed, 1f);
        p.blink = ((int) age + 37) % 95 < 4;
        return p;
    }

    private static int packArgb(int r, int g, int b, int a) {
        return ((a & 255) << 24) | ((r & 255) << 16) | ((g & 255) << 8) | (b & 255);
    }

    public static void buildNaiwa(MeshBuffer out, int behaviour, float lt, float age, float yRot, float xRot,
                                  float walkPos, float walkSpeed, String skin, String crown, int grassColor) {
        out.reset();
        if (out.skinP == null || out.skinP.length < NV * 3) {
            out.skinP = new float[NV * 3];
            out.skinN = new float[NV * 3];
        }
        Pose p = makePose(behaviour, lt, age, yRot, xRot, walkPos, walkSpeed, false);
        skinAll(p, out.skinP, out.skinN);

        String sk = skin == null ? "" : skin;
        String cr = crown == null ? "" : crown;
        boolean visSnow = "grass_block".equals(sk) && "snow".equals(cr);
        boolean visGrass = "grass_block".equals(sk) && !"snow".equals(cr);
        boolean visLeaf = sk.endsWith("_log");
        int gc = (grassColor & 0xffffff) != 0 ? grassColor : 0x91bd59;
        int grassR = (gc >> 16) & 255, grassG = (gc >> 8) & 255, grassB = gc & 255;

        int fi = p.faceMode == 1 ? 1 : (p.faceMode == 2 ? 2 : (p.blink ? 3 : 0));
        boolean eyesOpen = (fi == 0 || fi == 2);
        float tx = LoftNaiwaSpec.FACE_TILE_X[fi], ty = LoftNaiwaSpec.FACE_TILE_Y[fi];

        float[][] qp = {new float[3], new float[3], new float[3], new float[3]};
        float[][] qn = {new float[3], new float[3], new float[3], new float[3]};
        float[] u = new float[4], v = new float[4];
        int[] ci = new int[4];

        for (int q = 0; q < NQ; q++) {
            int kind = QKIND[q] & 255;
            int col;
            if (kind == K_BODY || kind == K_FACE) col = packArgb(255, 255, 255, 255);
            else if (kind == K_EYE_OPEN) {
                if (!eyesOpen) continue;
                col = packArgb(255, 255, 255, 255);
            } else if (kind == K_EYE_SQUINT) {
                if (eyesOpen) continue;
                col = packArgb(255, 255, 255, 255);
            } else if (kind == K_SNOW) {
                if (!visSnow) continue;
                col = packArgb(255, 255, 255, 255);
            } else if (kind == K_GRASS) {
                if (!visGrass) continue;
                col = packArgb(grassR, grassG, grassB, 255);
            } else if (kind == K_LEAF) {
                if (!visLeaf) continue;
                col = packArgb(112, 184, 71, 255);
            } else continue;

            for (int vi = 0; vi < 4; vi++) {
                int vIdx = QIDX[q * 4 + vi];
                for (int k = 0; k < 3; k++) {
                    qp[vi][k] = out.skinP[vIdx * 3 + k];
                    qn[vi][k] = out.skinN[vIdx * 3 + k];
                }
                if (kind == K_FACE) {
                    u[vi] = (tx + QUV[q * 8 + vi * 2]) / 512f;
                    v[vi] = (ty + QUV[q * 8 + vi * 2 + 1]) / 512f;
                } else {
                    u[vi] = QUV[q * 8 + vi * 2] / 512f;
                    v[vi] = QUV[q * 8 + vi * 2 + 1] / 512f;
                }
                ci[vi] = col;
            }
            out.quadN(qp, qn, u, v, ci);
        }
    }

    public static int smokePointCount() { return SMOKE_FIXED_VERTS.length; }

    public static float smokePointLocalY(int index) { return VPOS[SMOKE_FIXED_VERTS[index] * 3 + 1]; }

    public static void computeSmokeSampleWorld(float[] out, int outOffset, float age, float scale, float yOff,
                                               double ex, double ey, double ez, float yawDegrees) {
        Pose p = makePose(NaiwaEntity.LAUGH, age, 0f, 0f, 0f, 0f, 0f, true);
        float[] tp = new float[NV * 3], tn = new float[NV * 3];
        skinAll(p, tp, tn);
        double yawRad = Math.toRadians(yawDegrees);
        float cs = (float) Math.cos(yawRad), sn = (float) Math.sin(yawRad);
        for (int i = 0; i < SMOKE_FIXED_VERTS.length; i++) {
            int vi = SMOKE_FIXED_VERTS[i];
            float sx = tp[vi * 3] * scale, sy = tp[vi * 3 + 1] * scale + yOff, sz = tp[vi * 3 + 2] * scale;
            int b = outOffset + i * 3;
            out[b] = (float) ex + cs * sx - sn * sz;
            out[b + 1] = (float) ey + sy;
            out[b + 2] = (float) ez + sn * sx + cs * sz;
        }
    }

    /** Area-weighted random positions on skinned smooth body quads for real smoke particle emission. */
    public static void sampleRandomSmokePoints(float[] out, int count, RandomSource rng,
                                               float age, float scale, float yOff,
                                               double ex, double ey, double ez, float yawDegrees) {
        Pose p = makePose(NaiwaEntity.LAUGH, age, 0f, 0f, 0f, 0f, 0f, true);
        float[] tp = new float[NV * 3], tn = new float[NV * 3];
        skinAll(p, tp, tn);
        double yawRad = Math.toRadians(yawDegrees);
        float cs = (float) Math.cos(yawRad), sn = (float) Math.sin(yawRad);
        float total = SMOKE_QUAD_CDF[SMOKE_QUAD_CDF.length - 1];
        for (int i = 0; i < count; i++) {
            float target = rng.nextFloat() * total;
            int lo = 0, hi = SMOKE_QUAD_CDF.length - 1;
            while (lo < hi) {
                int mid = (lo + hi) >>> 1;
                if (SMOKE_QUAD_CDF[mid] < target) lo = mid + 1; else hi = mid;
            }
            int q = SMOKE_BODY_QUADS[lo];
            int i0 = QIDX[q * 4], i1 = QIDX[q * 4 + 1], i2 = QIDX[q * 4 + 2], i3 = QIDX[q * 4 + 3];
            float u = rng.nextFloat(), v = rng.nextFloat();
            float w00 = (1f - u) * (1f - v), w10 = u * (1f - v), w11 = u * v, w01 = (1f - u) * v;
            float lx = (tp[i0 * 3] * w00 + tp[i1 * 3] * w10 + tp[i2 * 3] * w11 + tp[i3 * 3] * w01) * scale;
            float ly = (tp[i0 * 3 + 1] * w00 + tp[i1 * 3 + 1] * w10 + tp[i2 * 3 + 1] * w11 + tp[i3 * 3 + 1] * w01) * scale + yOff;
            float lz = (tp[i0 * 3 + 2] * w00 + tp[i1 * 3 + 2] * w10 + tp[i2 * 3 + 2] * w11 + tp[i3 * 3 + 2] * w01) * scale;
            out[i * 3] = (float) ex + cs * lx - sn * lz;
            out[i * 3 + 1] = (float) ey + ly;
            out[i * 3 + 2] = (float) ez + sn * lx + cs * lz;
        }
    }
}
