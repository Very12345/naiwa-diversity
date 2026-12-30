package dev.naiwadiversity;

import java.util.ArrayList;
import java.util.Map;
import java.util.UUID;
import java.util.WeakHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Pre-break ambush cue: a lingering, echoing laugh and musical notes come from
 * the intact mimic block for LINGER_TICKS. Only then does the block break with
 * a short laugh and a Naiwa leap out.
 */
public final class AmbushSequence {
    public static final int LINGER_TICKS = 36;

    private static final class Cue {
        final BlockState state;
        final UUID playerId;
        int age;
        Cue(BlockState state, UUID playerId) {
            this.state = state;
            this.playerId = playerId;
        }
    }

    private static final Map<ServerLevel, Map<BlockPos, Cue>> CUES = new WeakHashMap<>();

    private AmbushSequence() {}

    public static boolean isPending(ServerLevel level, BlockPos pos) {
        Map<BlockPos, Cue> map = CUES.get(level);
        return map != null && map.containsKey(pos);
    }

    public static int pendingCount(ServerLevel level) {
        Map<BlockPos, Cue> map = CUES.get(level);
        return map == null ? 0 : map.size();
    }

    public static boolean start(ServerLevel level, BlockPos pos, BlockState state, ServerPlayer player) {
        Map<BlockPos, Cue> map = CUES.computeIfAbsent(level, k -> new java.util.LinkedHashMap<>());
        if (map.containsKey(pos)) return false;
        map.put(pos, new Cue(state, player.getUUID()));
        level.playSound(null, pos, NaiwaSounds.LINGER, SoundSource.HOSTILE, 2.5f, 1.0f);
        level.sendParticles(ParticleTypes.NOTE, pos.getX() + 0.5, pos.getY() + 0.9, pos.getZ() + 0.5,
            4, 0.3, 0.35, 0.3, 0.4);
        return true;
    }

    public static void cancel(ServerLevel level, BlockPos pos) {
        Map<BlockPos, Cue> map = CUES.get(level);
        if (map != null) map.remove(pos);
    }

    public static void tick(ServerLevel level) {
        Map<BlockPos, Cue> map = CUES.get(level);
        if (map == null || map.isEmpty()) return;
        for (Map.Entry<BlockPos, Cue> entry : new ArrayList<>(map.entrySet())) {
            BlockPos pos = entry.getKey();
            Cue cue = entry.getValue();
            if (level.getBlockState(pos) != cue.state || level.getDifficulty() == Difficulty.PEACEFUL
                    || !level.isSpawningMonsters()) {
                map.remove(pos);
                continue;
            }
            cue.age++;
            if (cue.age % 6 == 0) {
                level.sendParticles(ParticleTypes.NOTE, pos.getX() + 0.5, pos.getY() + 0.85, pos.getZ() + 0.5,
                    2, 0.25, 0.3, 0.25, 0.3);
            }
            if (cue.age >= LINGER_TICKS) {
                map.remove(pos);
                if (cue.state.getBlock() instanceof MimicBlock mimic) {
                    mimic.awaken(cue.state, level, pos, cue.playerId);
                }
            }
        }
    }

    static void clearAll() {
        CUES.clear();
    }
}
