package dev.naiwadiversity;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ambient.Bat;
import net.minecraft.world.entity.animal.bee.Bee;
import net.minecraft.world.entity.animal.cow.Cow;
import net.minecraft.world.entity.animal.equine.Horse;
import net.minecraft.world.entity.animal.equine.Llama;
import net.minecraft.world.entity.animal.feline.Cat;
import net.minecraft.world.entity.animal.fox.Fox;
import net.minecraft.world.entity.animal.pig.Pig;
import net.minecraft.world.entity.animal.rabbit.Rabbit;
import net.minecraft.world.entity.animal.sheep.Sheep;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.monster.Endermite;
import net.minecraft.world.entity.monster.Ghast;
import net.minecraft.world.entity.monster.Phantom;
import net.minecraft.world.entity.monster.Silverfish;
import net.minecraft.world.entity.monster.hoglin.Hoglin;
import net.minecraft.world.entity.monster.spider.Spider;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Explosion on laugh completion, area player statuses, mob laughing by body
 * shape (humanoid, crawler curling up, quadruped rearing ~90 degrees while
 * keeping its facing direction) and 3-block chain interference.
 */
public final class NaiwaChaos {
    public static final float EXPLOSION_RADIUS = 6.0f;
    public static final int MOB_LAUGH_TICKS = 100;
    public static final double CHAIN_INTERFERENCE_RANGE = 3.0;

    private static final class MobLaugh {
        final Mob mob;
        final String kind;
        int ticksLeft;
        int age;
        final float yaw;
        MobLaugh(Mob mob, String kind, int ticksLeft) {
            this.mob = mob;
            this.kind = kind;
            this.ticksLeft = ticksLeft;
            this.yaw = mob.getYRot();
        }
    }

    private static final Map<UUID, MobLaugh> MOB_LAUGHS = new HashMap<>();

    private NaiwaChaos() {}

    public static void register() {
        ServerTickEvents.END_LEVEL_TICK.register(NaiwaChaos::tickLevel);
        ServerLifecycleEvents.SERVER_STOPPED.register(server -> {
            MOB_LAUGHS.clear();
            SmokeFigure.clearAll();
        });
    }

    public static void explodeLaugh(ServerLevel level, NaiwaEntity naiwa) {
        Vec3 center = naiwa.position();
        level.sendParticles(ParticleTypes.EXPLOSION_EMITTER, center.x, center.y + 0.8, center.z, 1, 0, 0, 0, 0);
        level.sendParticles(ParticleTypes.EXPLOSION, center.x, center.y + 0.9, center.z, 6, 0.8, 0.8, 0.8, 0.05);
        level.sendParticles(ParticleTypes.LARGE_SMOKE, center.x, center.y + 1.0, center.z, 40, 1.5, 1.0, 1.5, 0.03);
        level.playSound(null, center.x, center.y, center.z, SoundEvents.GENERIC_EXPLODE.value(),
            SoundSource.HOSTILE, 4.0f, 0.85f);
        level.playSound(null, naiwa.blockPosition(), NaiwaSounds.SHORT, SoundSource.HOSTILE, 3.0f, 0.9f);

        DamageSource damage = NaiwaEffects.laughDamageSource(level);
        for (ServerPlayer player : new ArrayList<>(level.players())) {
            if (player.isSpectator()) continue;
            double distance = player.distanceTo(naiwa);
            if (distance > EXPLOSION_RADIUS) continue;
            float falloff = 1.0f - (float) (distance / EXPLOSION_RADIUS);
            player.hurtServer(level, damage, 2.0f + 4.0f * falloff);
            if (player.isAlive()) {
                player.knockback(0.85f, center.x - player.getX(), center.z - player.getZ(), damage, 0.0f);
                NaiwaEffects.applyQiqihar(level, player);
                NaiwaEffects.addComposure(player, NaiwaEffects.EXPLOSION_COMPOSURE);
            }
        }

        for (Entity entity : new ArrayList<>(java.util.stream.StreamSupport.stream(
                level.getAllEntities().spliterator(), false).toList())) {
            if (!(entity instanceof Mob mob) || !canLaughMob(mob)) continue;
            if (mob.distanceTo(naiwa) <= EXPLOSION_RADIUS) startMobLaugh(level, mob, MOB_LAUGH_TICKS);
        }

        // Big smoky laughing Naiwa forms over the blast and then dissipates.
        SmokeFigure.spawn(level, center, naiwa.getYRot());
    }

    public static boolean canLaughMob(Mob mob) {
        return mob != null && mob.isAlive() && !(mob instanceof NaiwaEntity)
            && !(mob instanceof Bat || mob instanceof Ghast || mob instanceof Phantom || mob instanceof Bee);
    }

    public static String classify(Mob mob) {
        if (mob instanceof Spider || mob instanceof Silverfish || mob instanceof Endermite) return "crawler";
        if (mob instanceof Cow || mob instanceof Sheep || mob instanceof Pig || mob instanceof Horse
                || mob instanceof Llama || mob instanceof Wolf || mob instanceof Fox || mob instanceof Cat
                || mob instanceof Rabbit || mob instanceof Hoglin) return "quadruped";
        return "humanoid";
    }

    public static void startMobLaugh(ServerLevel level, Mob mob, int ticks) {
        if (!canLaughMob(mob)) return;
        UUID id = mob.getUUID();
        MobLaugh existing = MOB_LAUGHS.get(id);
        if (existing != null) {
            existing.ticksLeft = Math.max(existing.ticksLeft, ticks);
            return;
        }
        String kind = classify(mob);
        MOB_LAUGHS.put(id, new MobLaugh(mob, kind, ticks));
        ((AttachmentTarget) mob).setAttached(NaiwaDiversity.MOB_LAUGH, kind);
        mob.setTarget(null);
        mob.getNavigation().stop();
        playMobLaugh(level, mob, kind, 0.8f);
    }

    public static int laughingMobCount(ServerLevel level) {
        int count = 0;
        for (MobLaugh e : MOB_LAUGHS.values()) {
            if (e.mob.level() == level && !e.mob.isRemoved()) count++;
        }
        return count;
    }

    public static void clearAll() {
        MOB_LAUGHS.clear();
        SmokeFigure.clearAll();
    }

    private static void playMobLaugh(Level level, Mob mob, String kind, float volume) {
        float pitch = kind.equals("crawler") ? 1.35f : kind.equals("quadruped") ? 0.72f : 0.95f;
        level.playSound(null, mob.blockPosition(), NaiwaSounds.SHORT, SoundSource.HOSTILE, volume, pitch);
    }

    public static void tickLevel(ServerLevel level) {
        List<Mob> candidates = new ArrayList<>();
        for (Entity e : level.getAllEntities()) {
            if (e instanceof Mob m && !(m instanceof NaiwaEntity) && m.isAlive()) candidates.add(m);
        }
        tickMobs(level, candidates);
    }

    static void tickForTest(ServerLevel level, List<Mob> candidates) {
        tickMobs(level, candidates);
    }

    private static void tickMobs(ServerLevel level, List<Mob> candidates) {
        for (MobLaugh entry : new ArrayList<>(MOB_LAUGHS.values())) {
            Mob mob = entry.mob;
            if (mob.level() != level) continue;
            entry.age++;
            if (!canLaughMob(mob) || --entry.ticksLeft <= 0) {
                MOB_LAUGHS.remove(mob.getUUID());
                ((AttachmentTarget) mob).removeAttached(NaiwaDiversity.MOB_LAUGH);
                continue;
            }
            // Stay still, drop targets and keep the original facing direction.
            mob.getNavigation().stop();
            mob.setTarget(null);
            var motion = mob.getDeltaMovement();
            mob.setDeltaMovement(0, motion.y, 0);
            mob.setYRot(entry.yaw);
            mob.setYBodyRot(entry.yaw);
            mob.setYHeadRot(entry.yaw);

            if (entry.age % 20 == 0) {
                playMobLaugh(level, mob, entry.kind, 0.65f);
                level.sendParticles(ParticleTypes.NOTE, mob.getX(), mob.getY() + mob.getBbHeight() + 0.2, mob.getZ(),
                    2, 0.3, 0.2, 0.3, 0.4);
            }

            // Interfere with creatures within 3 blocks: disrupt their AI and pass the laugh on.
            if (entry.age % 8 == 0) {
                List<Mob> nearbyMobs = candidates;
                for (Mob nearby : nearbyMobs) {
                    if (nearby == mob || nearby instanceof NaiwaEntity) continue;
                    if (mob.distanceToSqr(nearby) > CHAIN_INTERFERENCE_RANGE * CHAIN_INTERFERENCE_RANGE) continue;
                    nearby.setTarget(null);
                    nearby.getNavigation().stop();
                    if (canLaughMob(nearby) && !MOB_LAUGHS.containsKey(nearby.getUUID())) {
                        startMobLaugh(level, nearby, Mth.clamp(entry.ticksLeft, 40, MOB_LAUGH_TICKS));
                    }
                }
            }
        }
    }
}
