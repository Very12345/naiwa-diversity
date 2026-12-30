package dev.naiwadiversity;

import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageType;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;

/**
 * The Naiwa ambusher. From a broken mimic block it leaps out (LEAP), performs
 * the 14-second standard belly laugh (LAUGH), then explodes and vanishes.
 * Touching water at any point during LEAP or LAUGH stops the laugh and turns it
 * into a normal, friendly Naiwa (NORMAL) that stays with its player.
 */
public class NaiwaEntity extends Monster {
    public static final int LEAP = 0;
    public static final int LAUGH = 1;
    public static final int NORMAL = 2;

    public static final int LEAP_TICKS = 24;
    public static final int LAUGH_TICKS = 280;

    // Gentle non-damaging nudges while laughing; the main threat is the explosion + statuses.
    public static final int LAUGH_RANGE = 5;
    public static final double LAUGH_RANGE_SQR = LAUGH_RANGE * LAUGH_RANGE;
    public static final float LAUGH_NUDGE = 0.30f;
    public static final int PULSE_START = 10;
    public static final int PULSE_INTERVAL = 25;
    public static final int PULSE_END = 225;

    public static final ResourceKey<DamageType> LAUGH_DAMAGE_TYPE =
        ResourceKey.create(Registries.DAMAGE_TYPE, NaiwaDiversity.id("laugh"));

    private static final EntityDataAccessor<Integer> DATA_BEHAVIOUR =
        SynchedEntityData.defineId(NaiwaEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_LAUGH_TICKS =
        SynchedEntityData.defineId(NaiwaEntity.class, EntityDataSerializers.INT);

    private UUID ownerId;
    private boolean fullLaughPlayed;

    public NaiwaEntity(EntityType<? extends NaiwaEntity> type, Level level) {
        super(type, level);
        // Spawn eggs and /summon start belly-laughing directly; mimic blocks switch to LEAP first.
        entityData.set(DATA_BEHAVIOUR, LAUGH);
        entityData.set(DATA_LAUGH_TICKS, 0);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Monster.createMonsterAttributes()
            .add(Attributes.MAX_HEALTH, 24.0)
            .add(Attributes.MOVEMENT_SPEED, 0.26)
            .add(Attributes.FOLLOW_RANGE, 20.0);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BEHAVIOUR, LAUGH);
        builder.define(DATA_LAUGH_TICKS, 0);
    }

    public int getBehaviour() {
        return entityData.get(DATA_BEHAVIOUR);
    }

    public int getLaughTicks() {
        return entityData.get(DATA_LAUGH_TICKS);
    }

    private void setBehaviour(int behaviour) {
        entityData.set(DATA_BEHAVIOUR, behaviour);
    }

    public boolean isLeaping() {
        return getBehaviour() == LEAP;
    }

    public boolean isLaughing() {
        return getBehaviour() == LAUGH;
    }

    public boolean isNormal() {
        return getBehaviour() == NORMAL;
    }

    public UUID getOwnerId() {
        return ownerId;
    }

    public void setTriggerOwner(UUID ownerId) {
        if (ownerId != null) this.ownerId = ownerId;
    }

    public void beginLeap(Direction side) {
        setBehaviour(LEAP);
        entityData.set(DATA_LAUGH_TICKS, 0);
        fullLaughPlayed = false;
        setYRot(side.toYRot());
        setYHeadRot(side.toYRot());
        setYBodyRot(side.toYRot());
        setDeltaMovement(side.getStepX() * 0.30, 0.52, side.getStepZ() * 0.30);
    }

    @Override
    public void tick() {
        super.tick();
        if (level() instanceof ServerLevel server) {
            int behaviour = getBehaviour();
            if ((behaviour == LEAP || behaviour == LAUGH) && isTouchingWater(server)) {
                calmToNormal(server);
                return;
            }
            if (behaviour == LEAP) tickLeap(server);
            else if (behaviour == LAUGH) tickLaugh(server);
            else tickNormal(server);
        }
    }

    private void tickLeap(ServerLevel level) {
        getNavigation().stop();
        int ticks = getLaughTicks() + 1;
        if (ticks >= LEAP_TICKS) {
            entityData.set(DATA_LAUGH_TICKS, 0);
            setBehaviour(LAUGH);
            startBellyLaugh();
        } else {
            entityData.set(DATA_LAUGH_TICKS, ticks);
        }
    }

    private void startBellyLaugh() {
        if (fullLaughPlayed) return;
        playSound(NaiwaSounds.LAUGH, 3.0f, 1.0f);
        fullLaughPlayed = true;
    }

    private void tickLaugh(ServerLevel level) {
        int ticks = getLaughTicks();
        getNavigation().stop();
        setTarget(null);
        if (ticks > 3) {
            var motion = getDeltaMovement();
            setDeltaMovement(0, motion.y, 0);
        }
        startBellyLaugh();
        ServerPlayer viewer = nearestSurvivalPlayer(level, 24);
        if (viewer != null) getLookControl().setLookAt(viewer, 30f, 30f);
        if (ticks >= PULSE_START && ticks < PULSE_END && (ticks - PULSE_START) % PULSE_INTERVAL == 0) {
            laughNudge(level);
        }
        ticks++;
        if (ticks >= LAUGH_TICKS) {
            entityData.set(DATA_LAUGH_TICKS, LAUGH_TICKS);
            NaiwaChaos.explodeLaugh(level, this);
            discard();
        } else {
            entityData.set(DATA_LAUGH_TICKS, ticks);
        }
    }

    private void laughNudge(ServerLevel level) {
        DamageSource source = NaiwaEffects.laughDamageSource(level);
        for (ServerPlayer player : level.players()) {
            if (!player.isAlive() || player.isSpectator() || player.gameMode() != GameType.SURVIVAL) continue;
            if (player.distanceToSqr(this) > LAUGH_RANGE_SQR) continue;
            player.knockback(LAUGH_NUDGE, getX() - player.getX(), getZ() - player.getZ(), source, 0.0f);
        }
        level.sendParticles(ParticleTypes.NOTE, getX(), getY() + 1.3, getZ(), 3, 0.45, 0.35, 0.45, 0.4);
    }

    private boolean isTouchingWater(ServerLevel level) {
        var box = getBoundingBox().inflate(0.18);
        BlockPos min = BlockPos.containing(box.minX, box.minY, box.minZ);
        BlockPos max = BlockPos.containing(box.maxX - 1e-4, box.maxY - 1e-4, box.maxZ - 1e-4);
        for (BlockPos pos : BlockPos.betweenClosed(min, max)) {
            if (level.getBlockState(pos).is(Blocks.WATER)) return true;
        }
        return false;
    }

    private void calmToNormal(ServerLevel level) {
        setBehaviour(NORMAL);
        entityData.set(DATA_LAUGH_TICKS, 0);
        fullLaughPlayed = true;
        getNavigation().stop();
        setTarget(null);
        setDeltaMovement(0, 0, 0);
        if (ownerId == null) {
            ServerPlayer nearest = nearestSurvivalPlayer(level, 12);
            if (nearest != null) ownerId = nearest.getUUID();
        }
        playSound(NaiwaSounds.SHORT, 1.4f, 1.35f);
        level.sendParticles(ParticleTypes.HEART, getX(), getY() + 1.2, getZ(), 8, 0.5, 0.5, 0.5, 0.02);
    }

    private void tickNormal(ServerLevel level) {
        ServerPlayer owner = null;
        if (ownerId != null) {
            for (ServerPlayer player : level.players()) {
                if (player.getUUID().equals(ownerId)) { owner = player; break; }
            }
        }
        if (owner == null || !owner.isAlive()) {
            if (tickCount % 40 == 0) getNavigation().stop();
            return;
        }
        getLookControl().setLookAt(owner, 30f, 30f);
        if (distanceToSqr(owner) > 9.0) {
            if (tickCount % 10 == 0) getNavigation().moveTo(owner, 1.05);
        } else {
            getNavigation().stop();
        }
    }

    private ServerPlayer nearestSurvivalPlayer(ServerLevel level, double range) {
        ServerPlayer best = null;
        double bestDistance = range * range;
        for (ServerPlayer player : level.players()) {
            if (!player.isAlive() || player.isSpectator() || player.gameMode() != GameType.SURVIVAL) continue;
            double distance = player.distanceToSqr(this);
            if (distance <= bestDistance) {
                bestDistance = distance;
                best = player;
            }
        }
        return best;
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt("NaiwaBehaviour", getBehaviour());
        output.putInt("NaiwaLaughTicks", getLaughTicks());
        output.putBoolean("NaiwaFullLaughPlayed", fullLaughPlayed);
        if (ownerId != null) output.putString("NaiwaOwner", ownerId.toString());
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        int behaviour = Math.clamp(input.getIntOr("NaiwaBehaviour", LAUGH), LEAP, NORMAL);
        int maxTicks = behaviour == LEAP ? LEAP_TICKS : LAUGH_TICKS;
        entityData.set(DATA_BEHAVIOUR, behaviour);
        entityData.set(DATA_LAUGH_TICKS, Math.clamp(input.getIntOr("NaiwaLaughTicks", 0), 0, maxTicks));
        fullLaughPlayed = input.getBooleanOr("NaiwaFullLaughPlayed", behaviour != LEAP);
        input.getString("NaiwaOwner").ifPresent(raw -> {
            try {
                ownerId = UUID.fromString(raw);
            } catch (IllegalArgumentException ignored) {
                ownerId = null;
            }
        });
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return null;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource source) {
        return SoundEvents.GENERIC_HURT;
    }

    @Override
    protected SoundEvent getDeathSound() {
        return SoundEvents.GENERIC_DEATH;
    }

    @Override
    public boolean shouldDropExperience() {
        return false;
    }

    @Override
    protected boolean shouldDropLoot(ServerLevel level) {
        return false;
    }
}
