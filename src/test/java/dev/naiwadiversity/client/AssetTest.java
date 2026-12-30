package dev.naiwadiversity.client;

import com.google.gson.JsonParser;
import dev.naiwadiversity.GrassCrown;
import dev.naiwadiversity.SmokeNaiwaEntity;
import dev.naiwadiversity.Variant;
import dev.naiwadiversity.NaiwaEntity;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import net.minecraft.client.resources.model.cuboid.CuboidModel;

public final class AssetTest {
    static void model(String id) throws Exception {
        String file = "/assets/naiwadiversity/models/block/" + id + ".json";
        try (var input = AssetTest.class.getResourceAsStream(file);
             var reader = new InputStreamReader(input, StandardCharsets.UTF_8)) {
            CuboidModel.fromStream(reader);
        }
    }

    private static void verifyLaughAudio() throws Exception {
        String root = "/assets/naiwadiversity/";
        try (var manifest = AssetTest.class.getResourceAsStream(root + "sounds.json")) {
            var sounds = JsonParser.parseString(new String(manifest.readAllBytes(), StandardCharsets.UTF_8)).getAsJsonObject();
            String[][] expected = {
                {"entity.naiwa.lingering", "naiwa_lingering", "subtitles.naiwadiversity.lingering"},
                {"entity.naiwa.short", "naiwa_short", "subtitles.naiwadiversity.short"},
                {"entity.naiwa.laugh", "naiwa_laugh", "subtitles.naiwadiversity.laugh"}
            };
            var hashes = new java.util.HashSet<Integer>();
            for (String[] row : expected) {
                var event = sounds.getAsJsonObject(row[0]);
                if (event == null) throw new AssertionError("missing sound event " + row[0]);
                var choices = event.getAsJsonArray("sounds");
                if (choices.size() != 1 || !choices.get(0).getAsString().equals("naiwadiversity:" + row[1]))
                    throw new AssertionError("wrong mapping " + row[0]);
                if (!event.get("subtitle").getAsString().equals(row[2])) throw new AssertionError("subtitle " + row[0]);
                try (var handle = AssetTest.class.getResourceAsStream(root + "sounds/" + row[1] + ".ogg")) {
                    if (handle == null) throw new AssertionError("missing ogg " + row[1]);
                    var data = handle.readAllBytes();
                    var header = new String(data, 0, 64, StandardCharsets.ISO_8859_1);
                    int offset = header.indexOf("vorbis");
                    if (!header.startsWith("OggS") || offset < 0 || data[offset + 10] != 1
                            || !hashes.add(java.util.Arrays.hashCode(data)))
                        throw new AssertionError("expected distinct Vorbis sample " + row[1]);
                }
            }
            if (hashes.size() != 3) throw new AssertionError("three distinct laughs");
        }
        System.out.println("PASS lingering, short and belly-laugh Vorbis samples and sound mappings");
    }

    private static void verifyDamageType() throws Exception {
        try (var input = AssetTest.class.getResourceAsStream("/data/naiwadiversity/damage_type/laugh.json");
             var reader = new InputStreamReader(input, StandardCharsets.UTF_8)) {
            var json = JsonParser.parseReader(reader).getAsJsonObject();
            if (!json.get("message_id").getAsString().equals("naiwadiversity.laugh")
                    || !json.get("scaling").getAsString().equals("never"))
                throw new AssertionError("damage type json");
        }
        try (var input = AssetTest.class.getResourceAsStream("/data/minecraft/tags/damage_type/bypasses_armor.json")) {
            var tag = JsonParser.parseString(new String(input.readAllBytes(), StandardCharsets.UTF_8)).getAsJsonObject();
            boolean found = false;
            for (var e : tag.getAsJsonArray("values")) if (e.getAsString().equals("naiwadiversity:laugh")) found = true;
            if (!found) throw new AssertionError("laugh damage bypasses armor tag");
        }
        for (String icon : new String[]{"qiqihaer", "holding_back"}) {
            try (var input = AssetTest.class.getResourceAsStream(
                    "/assets/naiwadiversity/textures/mob_effect/" + icon + ".png");
                 var image = com.mojang.blaze3d.platform.NativeImage.read(input)) {
                if (image.getWidth() != 18 || image.getHeight() != 18) throw new AssertionError("effect icon " + icon);
            }
        }
        try (var zh = AssetTest.class.getResourceAsStream("/assets/naiwadiversity/lang/zh_cn.json");
             var en = AssetTest.class.getResourceAsStream("/assets/naiwadiversity/lang/en_us.json")) {
            var z = JsonParser.parseReader(new InputStreamReader(zh, StandardCharsets.UTF_8)).getAsJsonObject();
            var e = JsonParser.parseReader(new InputStreamReader(en, StandardCharsets.UTF_8)).getAsJsonObject();
            for (var key : new String[]{"entity.naiwadiversity.naiwa", "effect.naiwadiversity.qiqihaer",
                "effect.naiwadiversity.holding_back", "block.naiwadiversity.stone_naiwa",
                "item.naiwadiversity.stone_naiwa_spawn_egg", "itemGroup.naiwadiversity.variants"}) {
                if (!z.has(key) || !e.has(key)) throw new AssertionError("missing lang key " + key);
            }
            if (!z.get("death.attack.naiwadiversity.laugh").getAsString().equals("你笑死了"))
                throw new AssertionError("death message must be exactly 你笑死了");
            if (!z.get("effect.naiwadiversity.qiqihaer").getAsString().equals("齐齐哈尔")
                    || !z.get("effect.naiwadiversity.holding_back").getAsString().equals("努力绷住"))
                throw new AssertionError("status effect names");
        }
        System.out.println("PASS custom statuses, icons, damage tags and exact death message 你笑死了");
    }

    private static int argbAlpha(int c) { return c >>> 24; }

    private static void verifyEntityTextures() throws Exception {
        String atlasPath = "/assets/naiwadiversity/textures/entity/naiwa_voxel.png";
        try (var input = AssetTest.class.getResourceAsStream(atlasPath);
             var image = com.mojang.blaze3d.platform.NativeImage.read(input)) {
            if (image.getWidth() != 512 || image.getHeight() != 512)
                throw new AssertionError("voxel pixel atlas must be 512x512");
            int bt = image.getPixel(4, 4);
            if (argbAlpha(bt) != 255 || (bt & 255) < 250) throw new AssertionError("body white texel invalid");
            if (argbAlpha(image.getPixel(32 + 23, 0)) != 0) throw new AssertionError("face tile background must be alpha=0");
            int greenEyes = 0, pupils = 0, pinkTongue = 0, teeth = 0;
            for (int y = 0; y < 27; y++) {
                for (int x = 0; x < 24; x++) {
                    int c = image.getPixel(32 + x, y);
                    int r = c >> 16 & 255, g = c >> 8 & 255, b = c & 255;
                    if (argbAlpha(c) > 200 && g > r + 40 && g > b + 40) greenEyes++;
                    if (argbAlpha(c) > 200 && r < 50 && g < 60) pupils++;
                }
            }
            for (int y = 0; y < 27; y++) {
                for (int x = 0; x < 24; x++) {
                    int cm = image.getPixel(64 + x, y);
                    int r = cm >> 16 & 255, g = cm >> 8 & 255, b = cm & 255;
                    if (argbAlpha(cm) > 200 && r > 200 && g > 90 && b > 100) pinkTongue++;
                    if (argbAlpha(cm) > 200 && r > 230 && g > 225 && b > 200) teeth++;
                }
            }
            if (greenEyes < 20 || pupils < 8 || pinkTongue < 15 || teeth < 20)
                throw new AssertionError("voxel face atlas missing iris/pupil/tongue/teeth pixels");
        }
        var distinctBases = new java.util.HashSet<Integer>();
        for (var variant : Variant.values()) {
            int base = VoxelNaiwaSpec.baseColor(variant.id);
            distinctBases.add(base);
            int[] pal = VoxelNaiwaSpec.palette(variant.id);
            int bSum = pal[0] + pal[1] + pal[2], cSum = pal[3] + pal[4] + pal[5], hSum = pal[6] + pal[7] + pal[8];
            boolean warmBelly = bSum > 650 ? (pal[3] - pal[5]) >= (pal[0] - pal[2]) + 8 : cSum > bSum + 15;
            if (!warmBelly || hSum >= bSum - 10)
                throw new AssertionError("palette cream belly / dark hand mismatch for " + variant.id);
            String loftTex = "/assets/naiwadiversity/textures/entity/naiwa_loft/" + variant.id + ".png";
            try (var tin = AssetTest.class.getResourceAsStream(loftTex);
                 var timg = tin == null ? null : com.mojang.blaze3d.platform.NativeImage.read(tin)) {
                if (timg == null || timg.getWidth() != 512 || timg.getHeight() != 512)
                    throw new AssertionError("missing or invalid loft pixel skin texture " + loftTex);
            }
        }
        if (distinctBases.size() != 37) throw new AssertionError("expected 37 distinct material colors");
        System.out.println("PASS 512px HD voxel pixel atlas, crisp eye/mouth pixel art and 37 material palettes");
    }

    private static void verifyVoxelMesh(VoxelNaiwaModel.MeshBuffer buf, String label, boolean touchGround, int alphaExpect) {
        if (buf.quadCount() < 3000 || buf.quadCount() > 11500)
            throw new AssertionError(label + " unexpected voxel quad count " + buf.quadCount());
        float minY = Float.POSITIVE_INFINITY, maxY = -Float.POSITIVE_INFINITY;
        float minZ = Float.POSITIVE_INFINITY, maxZ = -Float.POSITIVE_INFINITY;
        var uvsSeen = new java.util.HashSet<Long>();
        boolean foundFaceUv = false;
        int stride = VoxelNaiwaModel.MeshBuffer.STRIDE;
        for (int q = 0; q < buf.quadCount(); q++) {
            int b = q * 4 * stride;
            if (buf.verts[b + 6] != buf.verts[b + stride + 6] || buf.verts[b + 7] != buf.verts[b + stride + 7]) foundFaceUv = true;
        }
        for (int i = 0; i < buf.vertexCount; i++) {
            int b = i * stride;
            for (int k = 0; k < 8; k++) if (!Float.isFinite(buf.verts[b + k])) throw new AssertionError(label + " non-finite vertex");
            float nx = buf.verts[b + 3], ny = buf.verts[b + 4], nz = buf.verts[b + 5];
            float nl = (float) Math.sqrt(nx * nx + ny * ny + nz * nz);
            if (Math.abs(nl - 1f) > 1e-3f) throw new AssertionError(label + " non-unit normal " + nl);
            float u = buf.verts[b + 6], v = buf.verts[b + 7];
            if (u < 0f || u > 1f || v < 0f || v > 1f) throw new AssertionError(label + " UV out of range");
            minY = Math.min(minY, buf.verts[b + 1]); maxY = Math.max(maxY, buf.verts[b + 1]);
            minZ = Math.min(minZ, buf.verts[b + 2]); maxZ = Math.max(maxZ, buf.verts[b + 2]);
            uvsSeen.add(Float.floatToIntBits(u) * 31L + Float.floatToIntBits(v));
            if (alphaExpect >= 0 && (buf.colors[i] >>> 24) != alphaExpect)
                throw new AssertionError(label + " unexpected alpha " + (buf.colors[i] >>> 24) + " != " + alphaExpect);
        }
        if (minY < -1e-4f) throw new AssertionError(label + " penetrates ground minY=" + minY);
        if (touchGround && minY > 0.005f) throw new AssertionError(label + " floats above ground minY=" + minY);
        if (!foundFaceUv) throw new AssertionError(label + " face quad with multi-UV texture mapping missing");
        if (uvsSeen.size() < 50) throw new AssertionError(label + " missing pixel-art UV texture mapping variety");
    }

    private static float maxY(VoxelNaiwaModel.MeshBuffer buf) {
        float m = -Float.POSITIVE_INFINITY;
        for (int i = 0; i < buf.vertexCount; i++) m = Math.max(m, buf.verts[i * VoxelNaiwaModel.MeshBuffer.STRIDE + 1]);
        return m;
    }

    private static void verifyModelPoses() throws Exception {
        var buf = new VoxelNaiwaModel.MeshBuffer(12000);
        VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.NORMAL, 0f, 12f, 0f, 0f, 0f, 0f, "stone", "", 0x91bd59);
        verifyVoxelMesh(buf, "normal", true, 255);

        VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.LEAP, 12f, 12f, 0f, 0f, 0f, 0f, "grass_block", "short_grass", 0x91bd59);
        verifyVoxelMesh(buf, "leap grass crown", true, 255);
        VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.LEAP, 12f, 12f, 0f, 0f, 0f, 0f, "oak_log", "", 0x91bd59);
        verifyVoxelMesh(buf, "leap log leaf crown", true, 255);

        for (int t = 0; t <= 280; t += 2) {
            VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.LAUGH, t, t, 0f, 0f, 0f, 0f, "sandstone", "", 0x91bd59);
            verifyVoxelMesh(buf, "laugh t=" + t, true, 255);
        }
        VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.LAUGH, 24f, 24f, 0f, 0f, 0f, 0f, "sandstone", "", 0x91bd59);
        float headUpMaxY = maxY(buf);
        VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.LAUGH, 56f, 56f, 0f, 0f, 0f, 0f, "sandstone", "", 0x91bd59);
        float bowMaxY = maxY(buf);
        if (bowMaxY > headUpMaxY - 0.08f)
            throw new AssertionError("head-down bow must be lower than head-up burst: bow=" + bowMaxY + " up=" + headUpMaxY);

        VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.LAUGH, 270f, 270f, 0f, 0f, 0f, 0f, "sandstone", "", 0x91bd59);
        float lyingMaxY = maxY(buf);
        float minZ = Float.POSITIVE_INFINITY, maxZ = -Float.POSITIVE_INFINITY;
        for (int i = 0; i < buf.vertexCount; i++) {
            float z = buf.verts[i * VoxelNaiwaModel.MeshBuffer.STRIDE + 2];
            minZ = Math.min(minZ, z); maxZ = Math.max(maxZ, z);
        }
        if (lyingMaxY > 1.6f || (maxZ - minZ) < 1.6f)
            throw new AssertionError("lying pose expected low & stretched: maxY=" + lyingMaxY + " zSpan=" + (maxZ - minZ));

        for (float w = 0f; w < 40f; w += 3.7f) {
            VoxelNaiwaModel.buildNaiwa(buf, NaiwaEntity.NORMAL, 0f, w, 25f, 10f, w, 1f, "oak_log", "", 0x91bd59);
            verifyVoxelMesh(buf, "walk " + w, true, 255);
        }

        int smokeN = VoxelNaiwaModel.smokePointCount();
        if (smokeN < 900) throw new AssertionError("smoke silhouette sample points too sparse: " + smokeN);
        float[] sp = new float[smokeN * 3];
        VoxelNaiwaModel.computeSmokeSampleWorld(sp, 0, 40f, 2.56f, 0f, 10.0, 100.0, -5.0, 0f);
        float sMinY = Float.POSITIVE_INFINITY, sMaxY = -Float.POSITIVE_INFINITY;
        float minX = Float.POSITIVE_INFINITY, maxX = -Float.POSITIVE_INFINITY;
        for (int i = 0; i < smokeN; i++) {
            float x = sp[i * 3], y = sp[i * 3 + 1], z = sp[i * 3 + 2];
            if (!Float.isFinite(x) || !Float.isFinite(y) || !Float.isFinite(z)) throw new AssertionError("non-finite smoke sample point");
            sMinY = Math.min(sMinY, y); sMaxY = Math.max(sMaxY, y);
            minX = Math.min(minX, x); maxX = Math.max(maxX, x);
        }
        float smokeHeight = sMaxY - 100.0f;
        if (smokeHeight < 4.2f || smokeHeight > 5.8f) throw new AssertionError("giant smoke height expected ~5m, got " + smokeHeight);
        if (sMinY - 100.0f < -0.05f || sMinY - 100.0f > 0.25f)
            throw new AssertionError("smoke sample feet should rest near ground, minOffset=" + (sMinY - 100.0f));
        if (maxX - minX < 1.5f) throw new AssertionError("smoke sample horizontal span too narrow");

        float a14 = SmokeNaiwaEntity.smokeAlphaAt(14f), a40 = SmokeNaiwaEntity.smokeAlphaAt(40f);
        if (SmokeNaiwaEntity.smokeAlphaAt(0f) != 0f || Math.abs(a14 - SmokeNaiwaEntity.PEAK_ALPHA) > 1e-5f
                || Math.abs(a40 - SmokeNaiwaEntity.PEAK_ALPHA) > 1e-5f)
            throw new AssertionError("smoke envelope mismatch");
        System.out.println("PASS voxel poses: pixel face, small head, big mouth, shoulder-front arms, ground contact and smoke envelope");
    }

    public static void run() throws Exception {
        verifyLaughAudio();
        verifyDamageType();
        verifyEntityTextures();
        model("mimic");
        model("grass_block_naiwa_snow");
        var icons = new java.util.HashSet<Integer>();
        for (var variant : dev.naiwadiversity.Variant.values()) {
            model(variant.id + "_naiwa");
            if (variant.isLog()) {
                model(variant.id + "_naiwa_x");
                model(variant.id + "_naiwa_z");
            }
            String egg = "/assets/naiwadiversity/textures/item/" + variant.id + "_naiwa_spawn_egg.png";
            try (var input = AssetTest.class.getResourceAsStream(egg);
                 var image = com.mojang.blaze3d.platform.NativeImage.read(input)) {
                if (image.getWidth() != 16 || image.getHeight() != 16 || image.getPixel(0,0) != 0
                        || !icons.add(java.util.Arrays.hashCode(image.getPixels()))) throw new AssertionError(egg);
            }
        }
        if (icons.size() != 37) throw new AssertionError("37 distinct egg icons");
        verifyModelPoses();
        if (GrassCrown.byId(null) != GrassCrown.SHORT_GRASS || GrassCrown.byId("not_a_plant") != GrassCrown.SHORT_GRASS)
            throw new AssertionError("crown registry");
        var tones = new java.util.HashSet<Integer>();
        for (int light : Face.LIGHT) {
            if (light <= 100 || light >= 255) throw new AssertionError("light range " + light);
            tones.add(light);
        }
        if (tones.size() != 6 || Face.LIGHT[2] < 175 || Face.LIGHT[3] < 185 || Face.shade(-1, 0, 0) != -1 || Face.shade(-1, 2, 2) == -1)
            throw new AssertionError("six faint tones with a faint smile pattern");
        System.out.println("PASS block models, 37 distinct egg icons, six-tone Naiwa faces and original entity assets");
    }
}
