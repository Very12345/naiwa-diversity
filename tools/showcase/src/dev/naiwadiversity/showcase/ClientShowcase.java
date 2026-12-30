package dev.naiwadiversity.showcase;

import dev.naiwadiversity.NaiwaDiversity;
import dev.naiwadiversity.NaiwaEntity;
import dev.naiwadiversity.SmokeFigure;
import dev.naiwadiversity.SmokeNaiwaEntity;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Difficulty;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.WorldDataConfiguration;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.phys.Vec3;

/** Test-only minimal single-subject close-up harness. Never packaged in the mod JAR. */
public final class ClientShowcase implements ClientModInitializer {
    private record FrozenNaiwa(int behaviour, int ticks, double x, double y, double z, float yaw) {}

    private record CameraSpec(double px, double py, double pz, float yaw, float pitch) {}

    private record Step(String file, Runnable serverAction, Consumer clientAction, int waitTicks, CameraSpec camera) {}

    @FunctionalInterface
    private interface Consumer { void accept(Minecraft mc); }

    private static final Map<UUID, FrozenNaiwa> FROZEN = new ConcurrentHashMap<>();
    private static EntityDataAccessor<Integer> dataBehaviour, dataLaughTicks;
    private static Field lifeTicksField;
    private static volatile int frozenSmokeAge = -1;

    private Path outDir;
    private boolean worldRequested;
    private int initTicks, totalTicks;
    private List<Step> steps;
    private int stepIndex = -1, stepTicks;
    private boolean stepStarted, clientApplied, shotStarted, shotDone, finished;
    private CompletableFuture<Void> serverFuture;
    private CameraSpec activeCamera;
    private final List<String> saved = new ArrayList<>();

    private static void ensureReflection() throws Exception {
        if (dataBehaviour == null) {
            var f1 = NaiwaEntity.class.getDeclaredField("DATA_BEHAVIOUR");
            f1.setAccessible(true);
            dataBehaviour = (EntityDataAccessor<Integer>) f1.get(null);
            var f2 = NaiwaEntity.class.getDeclaredField("DATA_LAUGH_TICKS");
            f2.setAccessible(true);
            dataLaughTicks = (EntityDataAccessor<Integer>) f2.get(null);
        }
        if (lifeTicksField == null) {
            lifeTicksField = SmokeNaiwaEntity.class.getDeclaredField("lifeTicks");
            lifeTicksField.setAccessible(true);
        }
    }

    @Override
    public void onInitializeClient() {
        outDir = Path.of(System.getProperty("naiwa.showcase.out", "showcase-out"));
        try { Files.createDirectories(outDir); } catch (Exception e) { throw new RuntimeException(e); }
        ClientTickEvents.END_CLIENT_TICK.register(this::tickClient);
        ServerTickEvents.END_LEVEL_TICK.register(level -> {
            try {
                ensureReflection();
                for (Entity e : level.getAllEntities()) {
                    if (e instanceof NaiwaEntity n) {
                        FrozenNaiwa f = FROZEN.get(n.getUUID());
                        if (f != null) {
                            n.setPos(f.x(), f.y(), f.z());
                            n.setYRot(f.yaw()); n.setYHeadRot(f.yaw()); n.setYBodyRot(f.yaw());
                            n.setDeltaMovement(Vec3.ZERO);
                            n.getEntityData().set(dataBehaviour, f.behaviour());
                            n.getEntityData().set(dataLaughTicks, f.ticks());
                        }
                    } else if (e instanceof SmokeNaiwaEntity se && frozenSmokeAge >= 0) {
                        lifeTicksField.setInt(se, frozenSmokeAge);
                        se.setDeltaMovement(Vec3.ZERO);
                    }
                }
            } catch (Exception ex) {
                throw new RuntimeException(ex);
            }
        });
    }

    private void tickClient(Minecraft mc) {
        if (finished) return;
        totalTicks++;
        try {
            mc.options.pauseOnLostFocus = false;
            if (mc.isPaused()) mc.gui.setScreen(null);
            // Freeze client-side smoke age and camera so screenshots are exact and steady.
            if (frozenSmokeAge >= 0 && mc.level != null) {
                ensureReflection();
                for (Entity e : mc.level.entitiesForRendering()) {
                    if (e instanceof SmokeNaiwaEntity se) {
                        lifeTicksField.setInt(se, frozenSmokeAge);
                        se.setDeltaMovement(Vec3.ZERO);
                    }
                }
            }
            if (activeCamera != null && mc.player != null && stepStarted) {
                applyCamera(mc, activeCamera);
            }

            if (totalTicks > 9000) throw new IllegalStateException("showcase timed out");
            if (mc.level == null || mc.player == null || mc.getSingleplayerServer() == null) {
                initTicks++;
                if (!worldRequested && initTicks > 300) {
                    worldRequested = true;
                    var settings = new LevelSettings("NaiwaShowcase", GameType.CREATIVE,
                        LevelSettings.DifficultySettings.DEFAULT, true, WorldDataConfiguration.DEFAULT)
                        .withDifficulty(Difficulty.NORMAL);
                    mc.createWorldOpenFlows().createFreshLevel("naiwa_showcase", settings,
                        WorldOptions.defaultWithRandomSeed(), WorldPresets::createNormalWorldDimensions, null);
                }
                return;
            }
            if (steps == null) steps = buildSteps(mc);
            if (stepIndex < 0) { stepIndex = 0; startStep(mc); }
            if (serverFuture != null && serverFuture.isDone()) {
                if (serverFuture.isCompletedExceptionally()) serverFuture.join();
                if (!clientApplied) {
                    clientApplied = true;
                    if (steps.get(stepIndex).clientAction != null) steps.get(stepIndex).clientAction.accept(mc);
                }
                stepTicks++;
                if (!shotStarted && stepTicks >= steps.get(stepIndex).waitTicks) {
                    shotStarted = true;
                    if (steps.get(stepIndex).file == null) advance(mc);
                    else takeScreenshot(mc, steps.get(stepIndex).file);
                } else if (shotDone) {
                    advance(mc);
                }
            }
        } catch (Throwable t) {
            finished = true;
            try {
                var sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                Files.writeString(outDir.resolve("error.txt"), sw.toString());
            } catch (Exception ignored) {}
            t.printStackTrace();
            System.exit(4);
        }
    }

    private static void applyCamera(Minecraft mc, CameraSpec c) {
        var p = mc.player;
        p.setPos(c.px(), c.py(), c.pz());
        p.setDeltaMovement(Vec3.ZERO);
        p.setYRot(c.yaw()); p.setXRot(c.pitch());
        p.yRotO = c.yaw(); p.xRotO = c.pitch();
        p.setYHeadRot(c.yaw()); p.setYBodyRot(c.yaw());
        p.yHeadRotO = c.yaw(); p.yBodyRotO = c.yaw();
        p.setOldPosAndRot();
    }

    private void advance(Minecraft mc) {
        stepIndex++;
        if (stepIndex >= steps.size()) {
            finished = true;
            try {
                Files.writeString(outDir.resolve("showcase_summary.txt"), String.join("\n", saved) + "\n");
            } catch (Exception ignored) {}
            System.out.println("SHOWCASE COMPLETE: " + saved.size() + " single-subject screenshots saved to " + outDir);
            System.exit(0);
            return;
        }
        startStep(mc);
    }

    private void startStep(Minecraft mc) {
        stepStarted = true; clientApplied = false; shotStarted = false; shotDone = false; stepTicks = 0;
        activeCamera = steps.get(stepIndex).camera;
        var server = mc.getSingleplayerServer();
        serverFuture = steps.get(stepIndex).serverAction != null ? server.submit(steps.get(stepIndex).serverAction)
            : CompletableFuture.completedFuture(null);
    }

    private void takeScreenshot(Minecraft mc, String name) {
        Screenshot.takeScreenshot(mc.gameRenderer.mainRenderTarget(), image -> {
            try {
                image.writeToFile(outDir.resolve(name));
                saved.add(name);
                System.out.println("Saved screenshot " + outDir.resolve(name));
            } catch (Exception e) {
                e.printStackTrace();
            } finally {
                image.close();
                shotDone = true;
            }
        });
    }

    private static void cmd(MinecraftServer server, String command) {
        CommandSourceStack src = server.createCommandSourceStack();
        server.getCommands().performPrefixedCommand(src, command);
    }

    private static void clearActors(ServerLevel level) {
        for (Entity e : new ArrayList<>(java.util.stream.StreamSupport.stream(level.getAllEntities().spliterator(), false).toList())) {
            if (!(e instanceof ServerPlayer)) e.discard();
        }
        FROZEN.clear();
        frozenSmokeAge = -1;
        dev.naiwadiversity.NaiwaChaos.clearAll();
    }

    private static NaiwaEntity spawnFrozen(ServerLevel level, String skin, String crown, int mode, int poseTicks,
                                           double x, double y, double z, float yaw) {
        var n = NaiwaDiversity.NAIWA.create(level, EntitySpawnReason.COMMAND);
        ((AttachmentTarget) n).setAttached(NaiwaDiversity.SKIN, skin);
        if (crown != null) ((AttachmentTarget) n).setAttached(NaiwaDiversity.CROWN, crown);
        n.setPos(x, y, z);
        n.setYRot(yaw); n.setYHeadRot(yaw); n.setYBodyRot(yaw);
        level.addFreshEntity(n);
        FROZEN.put(n.getUUID(), new FrozenNaiwa(mode, poseTicks, x, y, z, yaw));
        return n;
    }

    /** Player standing at floorY=101 (eye at 102.62) placed at distance d at azimuth around entity, looking at target. */
    private static CameraSpec cameraAtFloor(double floorY, double ex, double ey, double ez,
                                            double azimuthDeg, double dist, double targetY) {
        double az = Math.toRadians(azimuthDeg);
        double px = ex + Math.sin(az) * dist;
        double pz = ez + Math.cos(az) * dist;
        double py = floorY; // standing on floor
        double eyeY = floorY + 1.62;
        double dx = ex - px, dz = ez - pz, dy = targetY - eyeY;
        float yaw = (float) Math.toDegrees(Math.atan2(-dx, dz));
        float pitch = (float) Math.toDegrees(Math.atan2(-dy, Math.hypot(dx, dz)));
        return new CameraSpec(px, py, pz, yaw, pitch);
    }

    private List<Step> buildSteps(Minecraft mc) {
        List<Step> list = new ArrayList<>();
        var initCam = new CameraSpec(0.0, 101.0, 8.0, 180f, 5f);
        list.add(new Step(null, () -> {
            var server = mc.getSingleplayerServer();
            ServerLevel level = server.overworld();
            for (int bx = -48; bx <= 48; bx += 16) for (int bz = -48; bz <= 48; bz += 16)
                level.getChunkAt(new BlockPos(bx, 100, bz));
            level.players().get(0).connection.teleport(0.0, 101.0, 10.0, 180f, 5f);
            cmd(server, "time set noon");
            cmd(server, "weather clear");
            level.getGameRules().set(net.minecraft.world.level.gamerules.GameRules.SPAWN_MOBS, false, server);
            level.getGameRules().set(net.minecraft.world.level.gamerules.GameRules.SPAWN_MONSTERS, false, server);
            // Clean bright single-subject studio on white floor (top y=101), open sky above regardless of random seed hills.
            cmd(server, "fill -24 99 -24 24 100 24 minecraft:white_concrete");
            for (int y0 = 101; y0 < 245; y0 += 12) {
                int y1 = Math.min(244, y0 + 11);
                cmd(server, "fill -24 " + y0 + " -24 24 " + y1 + " 24 minecraft:air");
            }
            cmd(server, "fill -22 101 -22 -22 104 22 minecraft:white_concrete");
            cmd(server, "fill 22 101 -22 22 104 22 minecraft:white_concrete");
            cmd(server, "fill -22 101 -22 22 104 -22 minecraft:white_concrete");
            cmd(server, "fill -22 101 22 22 104 22 minecraft:white_concrete");
            clearActors(level);
        }, mc1 -> {
            mc1.options.setCameraType(CameraType.FIRST_PERSON);
            mc1.options.gamma().set(1.0);
            mc1.options.fov().set(45);
            if (!mc1.gui.hud.isHidden()) mc1.gui.hud.toggle();
        }, 90, initCam));

        // 1. ONE stone Naiwa, normal friendly belly-clutch, close-up, facing camera (entity yaw 0 faces +Z south).
        CameraSpec c1 = cameraAtFloor(101.0, 0.0, 101.0, 3.0, 0.0, 3.2, 101.95);
        list.add(new Step("01_voxel_idle_close.png", () -> {
            var level = mc.getSingleplayerServer().overworld();
            clearActors(level);
            spawnFrozen(level, "stone", null, NaiwaEntity.NORMAL, 0, 0.0, 101.0, 3.0, 0f);
            CameraSpec cam = cameraAtFloor(101.0, 0.0, 101.0, 3.0, 0.0, 3.2, 101.95);
            level.players().get(0).connection.teleport(cam.px(), cam.py(), cam.pz(), cam.yaw(), cam.pitch());
        }, mc1 -> mc1.options.fov().set(45), 35, c1));

        // 2. ONE sandstone Naiwa deep head-down belly laugh (t=56), 3/4 view so bow & mouth read clearly.
        CameraSpec c2 = cameraAtFloor(101.0, 0.0, 101.0, 3.0, -28.0, 3.3, 101.90);
        list.add(new Step("03_voxel_bow_close.png", () -> {
            var level = mc.getSingleplayerServer().overworld();
            clearActors(level);
            spawnFrozen(level, "sandstone", null, NaiwaEntity.LAUGH, 56, 0.0, 101.0, 3.0, 0f);
            CameraSpec cam = cameraAtFloor(101.0, 0.0, 101.0, 3.0, -28.0, 3.3, 101.90);
            level.players().get(0).connection.teleport(cam.px(), cam.py(), cam.pz(), cam.yaw(), cam.pitch());
        }, mc1 -> mc1.options.fov().set(45), 35, c2));

        // 3. ONE sandstone Naiwa open green eyes + open mouth laugh (t=210), front close-up.
        CameraSpec c3 = cameraAtFloor(101.0, 0.0, 101.0, 3.0, 12.0, 3.2, 101.95);
        list.add(new Step("02_voxel_bigmouth_laugh.png", () -> {
            var level = mc.getSingleplayerServer().overworld();
            clearActors(level);
            spawnFrozen(level, "sandstone", null, NaiwaEntity.LAUGH, 212, 0.0, 101.0, 3.0, 0f);
            CameraSpec cam = cameraAtFloor(101.0, 0.0, 101.0, 3.0, 12.0, 3.2, 101.95);
            level.players().get(0).connection.teleport(cam.px(), cam.py(), cam.pz(), cam.yaw(), cam.pitch());
        }, mc1 -> mc1.options.fov().set(45), 35, c3));

        // 5. Hands-on-head BEFORE smoke so no lingering smoke puff particles pollute the clean studio.
        CameraSpec c5 = cameraAtFloor(101.0, 0.0, 101.0, 3.0, 22.0, 3.4, 102.0);
        list.add(new Step("05_voxel_headhold_close.png", () -> {
            var level = mc.getSingleplayerServer().overworld();
            clearActors(level);
            spawnFrozen(level, "stone", null, NaiwaEntity.LAUGH, 130, 0.0, 101.0, 3.0, 0f);
            CameraSpec cam = cameraAtFloor(101.0, 0.0, 101.0, 3.0, 22.0, 3.4, 102.0);
            level.players().get(0).connection.teleport(cam.px(), cam.py(), cam.pz(), cam.yaw(), cam.pitch());
        }, mc1 -> mc1.options.fov().set(45), 35, c5));

        // 4. ONE giant smoke laughing Naiwa at peak alpha (lifeTicks frozen at 22 -> laugh tt=32), run last (spawns puff particles).
        CameraSpec c4 = cameraAtFloor(101.0, 0.0, 101.0, 0.0, 10.0, 9.5, 103.45);
        list.add(new Step("04_voxel_smoke_giant.png", () -> {
            var level = mc.getSingleplayerServer().overworld();
            clearActors(level);
            SmokeFigure.spawn(level, new Vec3(0.0, 101.0, 0.0), 0f);
            frozenSmokeAge = 22;
            CameraSpec cam = cameraAtFloor(101.0, 0.0, 101.0, 0.0, 10.0, 9.5, 103.45);
            level.players().get(0).connection.teleport(cam.px(), cam.py(), cam.pz(), cam.yaw(), cam.pitch());
        }, mc1 -> mc1.options.fov().set(48), 135, c4));

        return list;
    }
}
