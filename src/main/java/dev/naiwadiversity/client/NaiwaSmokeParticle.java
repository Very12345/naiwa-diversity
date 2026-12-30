package dev.naiwadiversity.client;

import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.particle.SingleQuadParticle;
import net.minecraft.client.particle.SpriteSet;

/**
 * Real smoke-puff particle (vanilla big_smoke sprite frames, soft OIT alpha blending) with controlled
 * size, cool grey tint and near-zero drift so overlapping puffs form a crisp smoke sculpture outline.
 */
public final class NaiwaSmokeParticle extends SingleQuadParticle {
    public NaiwaSmokeParticle(ClientLevel level, double x, double y, double z,
                              double vx, double vy, double vz, SpriteSet sprites) {
        super(level, x, y, z, vx, vy, vz, sprites.first());
        this.gravity = 0.0f;
        this.friction = 1.0f;
        this.hasPhysics = false;
        this.xd = vx;
        this.yd = vy;
        this.zd = vz;
        this.lifetime = 36 + this.random.nextInt(6);
        this.quadSize = 0.32f + this.random.nextFloat() * 0.08f; // full quad 0.64..0.80 blocks of soft feathered smoke
        this.rCol = 1.0f;
        this.gCol = 1.0f;
        this.bCol = 1.0f;
        this.roll = this.random.nextFloat() * 6.2831855f;
        this.oRoll = this.roll;
        this.alpha = 0f;
        setSprite(sprites.get(this.random));
    }

    @Override
    public void tick() {
        super.tick();
        float fadeIn = Math.min(1f, this.age / 4.0f);
        float fadeOut = Math.min(1f, (this.lifetime - this.age) / 10.0f);
        this.alpha = Math.max(0f, Math.min(fadeIn, fadeOut)) * 0.62f;
    }

    @Override
    public SingleQuadParticle.Layer getLayer() {
        return SingleQuadParticle.Layer.TRANSLUCENT;
    }
}
