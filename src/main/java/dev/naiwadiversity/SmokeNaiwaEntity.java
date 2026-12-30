package dev.naiwadiversity;

import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;

/**
 * Non-interactive, non-saving lifecycle anchor for the smoke Naiwa spawned on laugh explosion.
 * The visual sculpture itself is composed of real vanilla smoke particles emitted on the client
 * along the posed model surface (SmokeNaiwaParticles); no solid or translucent mesh is drawn.
 */
public class SmokeNaiwaEntity extends Entity {
    public static final int FORM_TICKS = 14;
    public static final int HOLD_END = 84;
    public static final int LIFE = 132;
    public static final float PEAK_ALPHA = 0.76f;

    private int lifeTicks;
    public int clientSmokeCursor;

    public int getLifeTicks() { return lifeTicks; }

    public SmokeNaiwaEntity(EntityType<? extends SmokeNaiwaEntity> type, Level level) {
        super(type, level);
        setNoGravity(true);
        this.noPhysics = true;
    }

    /** Returns {alpha, scale, yOffset, dissolve} for age in ticks (mirrors Python smoke_params). */
    public static float[] envelope(float age) {
        float form = smoothstep(0f, FORM_TICKS, age);
        float dissolve = age <= HOLD_END ? 0f : (age - HOLD_END) / (LIFE - HOLD_END);
        float alpha = PEAK_ALPHA * form * (1f - smoothstep(0f, 1f, dissolve));
        float scale = 2.08f + (2.56f - 2.08f) * form + 0.38f * dissolve;
        float yOff = -0.30f * (1f - form) + 0.95f * dissolve;
        return new float[]{alpha, scale, yOff, dissolve};
    }

    public static float smokeAlphaAt(float age) { return envelope(age)[0]; }

    private static float smoothstep(float a, float b, float x) {
        float t = Math.max(0f, Math.min(1f, (x - a) / (b - a)));
        return t * t * (3f - 2f * t);
    }

    @Override
    public void tick() {
        super.tick();
        lifeTicks++;
        setDeltaMovement(Vec3.ZERO);
        if (level() instanceof ServerLevel) {
            if (lifeTicks >= LIFE) discard();
        }
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {}

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        return false;
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {}

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {}

    @Override
    public boolean isPickable() { return false; }

    @Override
    public boolean isPushable() { return false; }
}
