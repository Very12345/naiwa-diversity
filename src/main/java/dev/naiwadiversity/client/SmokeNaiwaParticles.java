package dev.naiwadiversity.client;

import dev.naiwadiversity.NaiwaDiversity;
import dev.naiwadiversity.SmokeNaiwaEntity;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;

/**
 * Builds the giant smoke Naiwa out of real smoke-puff particles (NaiwaSmokeParticle using vanilla
 * big_smoke cloud textures on Minecraft's particle engine). Puff spawn positions are sampled randomly
 * (area-weighted) over the current posed Naiwa surface each tick, so real smoke particles piece together
 * a dense silhouette without mesh geometry. Rate follows the lifecycle envelope (form-in, hold, dissolve).
 */
public final class SmokeNaiwaParticles {
    /** New smoke puffs spawned per tick at peak hold (~39 tick life -> ~2300 live smoke puffs). */
    private static final float PUFFS_PER_TICK = 60f;
    private static float[] spawnBuf = new float[0];

    private SmokeNaiwaParticles() {}

    public static void init() {
        ClientTickEvents.END_CLIENT_TICK.register(SmokeNaiwaParticles::tickClient);
    }

    private static void tickClient(Minecraft mc) {
        if (mc.level == null) return;
        ClientLevel level = mc.level;
        for (Entity e : level.entitiesForRendering()) {
            if (e instanceof SmokeNaiwaEntity se && !se.isRemoved()) {
                emitFor(level, se);
            }
        }
    }

    private static void emitFor(ClientLevel level, SmokeNaiwaEntity se) {
        int age = se.getLifeTicks();
        if (age >= SmokeNaiwaEntity.LIFE) return;
        float[] env = SmokeNaiwaEntity.envelope(age);
        float alpha = env[0], scale = env[1], yOff = env[2], dissolve = env[3];
        float density = age < SmokeNaiwaEntity.FORM_TICKS
            ? 0.35f + 0.65f * (alpha / SmokeNaiwaEntity.PEAK_ALPHA)
            : (1f - dissolve);
        if (density <= 0.03f) return;

        // clientSmokeCursor stores a milli-particle accumulator so fractional rates never drift.
        se.clientSmokeCursor += Math.round(PUFFS_PER_TICK * density * 1000f);
        int count = se.clientSmokeCursor / 1000;
        se.clientSmokeCursor %= 1000;
        if (count <= 0) return;
        if (spawnBuf.length < count * 3) spawnBuf = new float[count * 4];

        RandomSource rng = level.getRandom();
        VoxelNaiwaModel.sampleRandomSmokePoints(spawnBuf, count, rng, age, scale, yOff,
            se.getX(), se.getY(), se.getZ(), se.getYRot());
        for (int i = 0; i < count; i++) {
            level.addParticle(NaiwaDiversity.NAIWA_SMOKE, spawnBuf[i * 3], spawnBuf[i * 3 + 1], spawnBuf[i * 3 + 2], 0.0, 0.0, 0.0);
        }
    }
}
