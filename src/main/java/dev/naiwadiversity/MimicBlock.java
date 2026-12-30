package dev.naiwadiversity;

import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.*;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.sounds.SoundSource;
import java.util.UUID;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

public class MimicBlock extends HorizontalDirectionalBlock {
    static final int INTERVAL = 5;
    public final Variant variant;

    MimicBlock(Properties properties, Variant variant) {
        super(properties);
        this.variant = variant;
        registerDefaultState(defaultBlockState().setValue(FACING, Direction.NORTH));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING);
    }

    @Override
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        Direction face = context.getClickedFace();
        if (face.getAxis().isVertical()) face = context.getHorizontalDirection().getOpposite();
        return defaultBlockState().setValue(FACING, face);
    }

    @Override
    protected void onPlace(BlockState state, Level level, BlockPos pos, BlockState old, boolean moved) {
        if (!level.isClientSide()) level.scheduleTick(pos, this, INTERVAL);
    }

    static boolean open(BlockGetter world, BlockPos top, Direction side) {
        BlockPos front = top.relative(side);
        return world.getBlockState(front).isAir() && world.getBlockState(front.below()).isAir();
    }

    boolean hasExit(BlockGetter world, BlockPos top, Direction side) {
        if (variant == Variant.PACKED_ICE || variant == Variant.GRASS) {
            var front = top.relative(side);
            if (!world.getBlockState(front).isAir()) return false;
            var feet = world.getBlockState(front.below());
            return feet.isAir() || (feet.is(Blocks.SNOW)
                && feet.getValue(net.minecraft.world.level.block.SnowLayerBlock.LAYERS) == 1);
        }
        return open(world, top, side);
    }

    // Grass camouflage is inert. In particular it cannot propagate via random ticks.
    @Override
    protected boolean isRandomlyTicking(BlockState state) { return false; }

    boolean triggers(GameType mode, double distanceSquared) {
        return (mode == GameType.SURVIVAL || mode == GameType.CREATIVE) && distanceSquared <= variant.range * variant.range;
    }

    @Override
    protected void tick(BlockState state, ServerLevel level, BlockPos top, RandomSource random) {
        if (level.getBlockState(top) != state) return;
        if (AmbushSequence.isPending(level, top)) {
            level.scheduleTick(top, this, INTERVAL);
            return;
        }
        if (level.getDifficulty() != Difficulty.PEACEFUL && level.isSpawningMonsters()) {
            ServerPlayer target = findTarget(state, level, top);
            if (target != null && matchesBase(state, level.getBlockState(top.below()))
                    && hasExit(level, top, state.getValue(FACING))) {
                AmbushSequence.start(level, top, state, target);
            }
        }
        level.scheduleTick(top, this, INTERVAL);
    }

    private ServerPlayer findTarget(BlockState state, ServerLevel level, BlockPos top) {
        Direction face = state.getValue(FACING);
        Vec3 origin = Vec3.atCenterOf(top).relative(face, variant == Variant.AIR ? 0 : .501);
        for (var player : level.players()) {
            if (!player.isAlive() || !triggers(player.gameMode(),
                    player.distanceToSqr(top.getX() + .5, top.getY() + .5, top.getZ() + .5))) continue;
            Vec3 eyes = player.getEyePosition();
            if (eyes.subtract(origin).dot(face.getUnitVec3()) <= 0
                    || !level.isLoaded(top.relative(face))) continue;
            var sight = new ClipContext(origin, eyes, ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, player);
            if (level.clip(sight).getType() != HitResult.Type.MISS) continue;
            return (ServerPlayer) player;
        }
        return null;
    }

    boolean matchesBase(BlockState state, BlockState lower) {
        return lower.is(variant.base);
    }

    boolean awaken(BlockState state, ServerLevel level, BlockPos top) {
        return awaken(state, level, top, null);
    }

    boolean awaken(BlockState state, ServerLevel level, BlockPos top, UUID ownerId) {
        Direction side = state.getValue(FACING);
        BlockPos base = top.below();
        BlockState lower = level.getBlockState(base);
        if (level.getBlockState(top) != state || !matchesBase(state, lower) ||
                !level.isLoaded(top.relative(side)) || !hasExit(level, top, side)) return false;
        AmbushSequence.cancel(level, top);
        var naiwa = NaiwaDiversity.NAIWA.create(level, EntitySpawnReason.TRIGGERED);
        if (naiwa == null) return false;
        BlockPos spawnPos = variant == Variant.AIR ? top : base;
        naiwa.snapTo(spawnPos.getX() + .5, spawnPos.getY(), spawnPos.getZ() + .5, side.toYRot(), 0);
        naiwa.setYHeadRot(side.toYRot());
        naiwa.setYBodyRot(side.toYRot());
        naiwa.setTriggerOwner(ownerId);
        ((AttachmentTarget) naiwa).setAttached(NaiwaDiversity.SKIN, variant.id);
        if (variant == Variant.GRASS) {
            var crown = level.getBlockState(top.above()).is(Blocks.SNOW)
                ? GrassCrown.SNOW : GrassCrown.pick(level, top, level.getRandom());
            ((AttachmentTarget) naiwa).setAttached(NaiwaDiversity.CROWN, crown.id);
            ((AttachmentTarget) naiwa).setAttached(NaiwaDiversity.GRASS_COLOR, GrassCrown.grassColor(level, top));
        } else if (variant == Variant.POPLAR) {
            ((AttachmentTarget) naiwa).setAttached(NaiwaDiversity.CROWN, LogMimicBlock.poplarLeaves(level, top));
        }
        // Leap out of the broken blocks first; the full belly laugh begins after the jump.
        naiwa.beginLeap(side);

        // Insert first. A rejected entity must never consume either block.
        if (!level.addFreshEntity(naiwa)) return false;
        if (naiwa.isRemoved() || level.getBlockState(top) != state || level.getBlockState(base) != lower
                || !hasExit(level, top, side)) {
            naiwa.discard();
            return false;
        }
        if (variant == Variant.AIR) {
            if (!level.setBlockAndUpdate(top, Blocks.AIR.defaultBlockState())) {
                naiwa.discard();
                return false;
            }
            level.playSound(null, top, NaiwaSounds.SHORT, SoundSource.HOSTILE, 3.0f, 1.1f);
            naiwa.spawnAnim();
            return true;
        }
        BlockState air = Blocks.AIR.defaultBlockState();
        int flags = UPDATE_CLIENTS | UPDATE_KNOWN_SHAPE;
        if (!level.setBlock(top, air, flags)) {
            naiwa.discard();
            return false;
        }
        if (level.getBlockState(base) != lower || !level.setBlock(base, air, flags)) {
            if (level.getBlockState(top).isAir()) level.setBlockAndUpdate(top, state);
            naiwa.discard();
            return false;
        }
        for (BlockPos pos : new BlockPos[]{top, base}) {
            level.updateNeighborsAt(pos, pos.equals(top) ? this : variant.base);
            air.updateNeighbourShapes(level, pos, UPDATE_ALL);
        }
        level.levelEvent(2001, top, Block.getId(state));
        level.playSound(null, top, NaiwaSounds.SHORT, SoundSource.HOSTILE, 3.0f, 1.05f);
        naiwa.spawnAnim();
        return true;
    }

    @Override
    public void playerDestroy(ServerLevel level, ServerPlayer player, BlockPos pos, BlockState state,
                              BlockEntity blockEntity, ItemStack stack) {
        super.playerDestroy(level, player, pos, state, blockEntity, stack);
        AmbushSequence.cancel(level, pos);
        level.playSound(null, pos, NaiwaSounds.SHORT, SoundSource.BLOCKS, 2.0f, 1.15f);
    }

}
