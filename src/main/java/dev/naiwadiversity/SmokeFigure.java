package dev.naiwadiversity;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.phys.Vec3;

/**
 * Spawns and tracks the giant smoke Naiwa sculpture after an explosion.
 * Lifecycle is driven by one non-saving anchor entity; its outline is rendered on clients
 * using real vanilla smoke particles sampled along the posed Naiwa surface.
 */
public final class SmokeFigure {
    private static final Set<SmokeNaiwaEntity> ACTIVE = new LinkedHashSet<>();

    private SmokeFigure() {}

    public static void spawn(ServerLevel level, Vec3 origin, float yaw) {
        SmokeNaiwaEntity entity = new SmokeNaiwaEntity(NaiwaDiversity.SMOKE_NAIWA, level);
        entity.setPos(origin.x, origin.y, origin.z);
        entity.setYRot(yaw);
        entity.setYHeadRot(yaw);
        entity.setYBodyRot(yaw);
        level.addFreshEntity(entity);
        ACTIVE.add(entity);
    }

    public static void clearAll() {
        for (SmokeNaiwaEntity e : new ArrayList<>(ACTIVE)) {
            if (!e.isRemoved()) e.discard();
        }
        ACTIVE.clear();
    }

    public static int activeCount(ServerLevel level) {
        return activeEntities(level).size();
    }

    public static List<SmokeNaiwaEntity> activeEntities(ServerLevel level) {
        ACTIVE.removeIf(e -> e.isRemoved() || !e.isAlive());
        List<SmokeNaiwaEntity> list = new ArrayList<>();
        for (SmokeNaiwaEntity e : ACTIVE) if (e.level() == level) list.add(e);
        return list;
    }

    public static void tickLevel(ServerLevel level) {
        ACTIVE.removeIf(e -> e.isRemoved() || !e.isAlive());
    }
}
