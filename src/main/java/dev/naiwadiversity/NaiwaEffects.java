package dev.naiwadiversity;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.Holder;
import net.minecraft.core.Registry;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.BossEvent;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageType;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectCategory;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.util.Mth;

/**
 * Registers and ticks the Qiqihar ("齐齐哈尔") and Holding Back ("努力绷住")
 * effects and the player's composure ("绷住值") loop.
 */
public final class NaiwaEffects {
    public static final int QIQIHAER_TICKS = 100;        // 5s forced laugh
    public static final int HOLDING_BACK_TICKS = 160;    // 8s effort-hold
    public static final float EXPLOSION_COMPOSURE = 38.0f;
    public static final float AFTER_LAUGH_DAMAGE = 3.0f; // 1.5 hearts when a laugh finishes
    public static final float DECAY_PER_TICK = 0.08f;    // ~1.6/s natural recovery
    public static final float HOLD_GAIN_PER_TICK = 0.30f; // ~6/s while holding back
    public static final float MAX_COMPOSURE = 250.0f;

    public static MobEffect QIQIHAER_EFFECT;
    public static MobEffect HOLDING_BACK_EFFECT;
    public static Holder<MobEffect> QIQIHAER;
    public static Holder<MobEffect> HOLDING_BACK;

    private static final Set<UUID> WAS_QIQIHAER = new HashSet<>();
    private static final Map<UUID, Float> OVER_TIMER = new HashMap<>();
    private static final Map<UUID, ServerBossEvent> BARS = new HashMap<>();

    private NaiwaEffects() {}

    private static final class LaughStatusEffect extends MobEffect {
        LaughStatusEffect(MobEffectCategory category, int color, net.minecraft.core.particles.ParticleOptions particle) {
            super(category, color, particle);
        }
    }

    public static void register() {
        QIQIHAER_EFFECT = new LaughStatusEffect(MobEffectCategory.HARMFUL, 0xF2C94C, ParticleTypes.NOTE)
            .addAttributeModifier(Attributes.MOVEMENT_SPEED, NaiwaDiversity.id("qiqihaer_speed"), -0.99,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL)
            .addAttributeModifier(Attributes.FLYING_SPEED, NaiwaDiversity.id("qiqihaer_fly"), -0.9,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
        Registry.register(BuiltInRegistries.MOB_EFFECT, NaiwaDiversity.id("qiqihaer"), QIQIHAER_EFFECT);

        HOLDING_BACK_EFFECT = new LaughStatusEffect(MobEffectCategory.NEUTRAL, 0xA8D08D, ParticleTypes.NOTE)
            .addAttributeModifier(Attributes.MOVEMENT_SPEED, NaiwaDiversity.id("holding_back_speed"), -0.2,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
        Registry.register(BuiltInRegistries.MOB_EFFECT, NaiwaDiversity.id("holding_back"), HOLDING_BACK_EFFECT);

        QIQIHAER = BuiltInRegistries.MOB_EFFECT.wrapAsHolder(QIQIHAER_EFFECT);
        HOLDING_BACK = BuiltInRegistries.MOB_EFFECT.wrapAsHolder(HOLDING_BACK_EFFECT);

        ServerTickEvents.END_LEVEL_TICK.register(NaiwaEffects::tickLevel);
        ServerLifecycleEvents.SERVER_STOPPED.register(server -> clearAll());
    }

    static void clearAll() {
        WAS_QIQIHAER.clear();
        OVER_TIMER.clear();
        BARS.clear();
    }

    public static DamageSource laughDamageSource(ServerLevel level) {
        Holder<DamageType> type = level.registryAccess()
            .lookupOrThrow(Registries.DAMAGE_TYPE).getOrThrow(NaiwaEntity.LAUGH_DAMAGE_TYPE);
        return new DamageSource(type);
    }

    public static boolean isQiqihar(LivingEntity entity) {
        return QIQIHAER != null && entity.hasEffect(QIQIHAER);
    }

    public static boolean isHoldingBack(LivingEntity entity) {
        return HOLDING_BACK != null && entity.hasEffect(HOLDING_BACK);
    }

    public static float getComposure(LivingEntity entity) {
        return ((AttachmentTarget) entity).getAttachedOrElse(NaiwaDiversity.COMPOSURE, 0.0f);
    }

    public static void setComposure(LivingEntity entity, float value) {
        ((AttachmentTarget) entity).setAttached(NaiwaDiversity.COMPOSURE,
            Math.clamp(value, 0.0f, MAX_COMPOSURE));
    }

    public static void addComposure(LivingEntity entity, float amount) {
        setComposure(entity, getComposure(entity) + amount);
    }

    public static void applyQiqihar(ServerLevel level, ServerPlayer player) {
        if (!player.isAlive() || player.isSpectator()) return;
        player.addEffect(new MobEffectInstance(QIQIHAER, QIQIHAER_TICKS, 0, false, true, true));
        WAS_QIQIHAER.add(player.getUUID());
    }

    public static void tickLevel(ServerLevel level) {
        for (ServerPlayer player : new java.util.ArrayList<>(level.players())) {
            if (!player.isAlive()) {
                WAS_QIQIHAER.remove(player.getUUID());
                OVER_TIMER.remove(player.getUUID());
                hideBar(player, true);
                continue;
            }
            UUID id = player.getUUID();
            float value = getComposure(player);
            boolean qiqihar = isQiqihar(player);
            boolean holding = isHoldingBack(player);

            if (qiqihar) {
                WAS_QIQIHAER.add(id);
                var motion = player.getDeltaMovement();
                player.setDeltaMovement(0, motion.y, 0);
                if (player.tickCount % 20 == 0) {
                    level.playSound(null, player.blockPosition(), NaiwaSounds.SHORT, SoundSource.PLAYERS,
                        1.1f, 0.92f + player.getRandom().nextFloat() * 0.25f);
                    level.sendParticles(ParticleTypes.NOTE, player.getX(), player.getY() + 1.7, player.getZ(),
                        3, 0.4, 0.3, 0.4, 0.4);
                }
            } else if (WAS_QIQIHAER.remove(id)) {
                // Qiqihar just ended -> forced into Holding Back, and losing HP after laughing.
                holding = true;
                player.addEffect(new MobEffectInstance(HOLDING_BACK, HOLDING_BACK_TICKS, 0, false, true, true));
                player.hurtServer(level, laughDamageSource(level), AFTER_LAUGH_DAMAGE);
            }

            if (player.isAlive()) {
                if (holding && isHoldingBack(player)) {
                    value = Math.min(MAX_COMPOSURE, value + HOLD_GAIN_PER_TICK);
                    if (player.tickCount % 35 == 0) {
                        level.playSound(null, player.blockPosition(), NaiwaSounds.SHORT, SoundSource.PLAYERS,
                            0.3f, 1.45f);
                    }
                } else if (!qiqihar && value <= 100.0f) {
                    value = Math.max(0.0f, value - DECAY_PER_TICK);
                }
            }
            setComposure(player, value);

            if (value > 100.0f && player.isAlive() && !qiqihar) {
                float excess = value - 100.0f;
                float interval = Mth.clamp(240.0f - excess * 5.0f, 40.0f, 240.0f);
                float timer = OVER_TIMER.getOrDefault(id, 0.0f) + 1.0f;
                if (timer >= interval) {
                    timer = 0.0f;
                    player.removeEffect(HOLDING_BACK);
                    applyQiqihar(level, player);
                }
                OVER_TIMER.put(id, timer);
            } else {
                OVER_TIMER.put(id, 0.0f);
            }
            updateBar(player, value);
        }
    }

    private static void updateBar(ServerPlayer player, float value) {
        UUID id = player.getUUID();
        if (value <= 0.5f) {
            hideBar(player, false);
            return;
        }
        ServerBossEvent bar = BARS.get(id);
        if (bar == null) {
            bar = new ServerBossEvent(UUID.randomUUID(), Component.literal(""),
                BossEvent.BossBarColor.YELLOW, BossEvent.BossBarOverlay.PROGRESS);
            BARS.put(id, bar);
        }
        boolean high = value > 100.0f;
        bar.setName(Component.translatable(high ? "naiwadiversity.composure_high" : "naiwadiversity.composure",
            String.valueOf(Math.round(value))));
        bar.setProgress(Mth.clamp(value / 100.0f, 0.0f, 1.0f));
        bar.setColor(high ? BossEvent.BossBarColor.RED : value > 65 ? BossEvent.BossBarColor.YELLOW
            : BossEvent.BossBarColor.GREEN);
        if (!bar.getPlayers().contains(player) && player.connection != null) bar.addPlayer(player);
    }

    private static void hideBar(ServerPlayer player, boolean forceRemove) {
        ServerBossEvent bar = BARS.get(player.getUUID());
        if (bar != null && (forceRemove || !bar.getPlayers().isEmpty())) {
            if (bar.getPlayers().contains(player)) bar.removePlayer(player);
        }
        if (forceRemove) BARS.remove(player.getUUID());
    }

}
