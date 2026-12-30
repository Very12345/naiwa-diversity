package dev.naiwadiversity;

import com.mojang.serialization.Codec;
import java.util.LinkedHashMap;
import java.util.Map;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.fabricmc.fabric.api.creativetab.v1.FabricCreativeModeTab;
import net.fabricmc.fabric.api.creativetab.v1.CreativeModeTabEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerChunkEvents;
import net.fabricmc.fabric.api.event.player.UseBlockCallback;
import net.fabricmc.fabric.api.object.builder.v1.entity.FabricDefaultAttributeRegistry;
import net.minecraft.core.Registry;
import net.minecraft.core.particles.ParticleType;
import net.minecraft.core.particles.SimpleParticleType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.item.component.TypedEntityData;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockBehaviour;

public final class NaiwaDiversity implements ModInitializer {
    public static final String ID = "naiwadiversity";
    public static final Map<Block, MimicBlock> MIMICS = new LinkedHashMap<>();
    public static final Map<Block, LeafMimicBlock> LEAVES = new LinkedHashMap<>();
    // Kept out of MIMICS: world generation must never select ordinary air.
    public static MimicBlock AIR_FACE;
    static final Map<Block, SpawnEggItem> EGGS = new LinkedHashMap<>();
    static final ResourceKey<CreativeModeTab> TAB = ResourceKey.create(Registries.CREATIVE_MODE_TAB, id("variants"));
    // Keep the 0.2.x attachment key for saved entities and eggs.
    public static final AttachmentType<String> SKIN = AttachmentRegistry.create(id("rock"), builder -> builder
        .persistent(Codec.STRING)
        .syncWith(ByteBufCodecs.STRING_UTF8, AttachmentSyncPredicate.all()));
    public static final AttachmentType<String> CROWN = AttachmentRegistry.create(id("crown"), builder -> builder
        .persistent(Codec.STRING)
        .syncWith(ByteBufCodecs.STRING_UTF8, AttachmentSyncPredicate.all()));
    public static final AttachmentType<Integer> GRASS_COLOR = AttachmentRegistry.create(id("grass_color"), builder -> builder
        .persistent(Codec.INT)
        .syncWith(ByteBufCodecs.VAR_INT, AttachmentSyncPredicate.all()));
    public static final AttachmentType<Float> COMPOSURE = AttachmentRegistry.create(id("composure"), builder -> builder
        .persistent(Codec.FLOAT)
        .syncWith(ByteBufCodecs.FLOAT, AttachmentSyncPredicate.all()));
    public static final AttachmentType<String> MOB_LAUGH = AttachmentRegistry.create(id("mob_laugh"), builder -> builder
        .syncWith(ByteBufCodecs.STRING_UTF8, AttachmentSyncPredicate.all()));

    public static final ResourceKey<EntityType<?>> NAIWA_KEY = ResourceKey.create(Registries.ENTITY_TYPE, id("naiwa"));
    /** The custom milk-frog ambusher. All 37 variants wake into this entity. */
    public static final EntityType<NaiwaEntity> NAIWA = Registry.register(BuiltInRegistries.ENTITY_TYPE, NAIWA_KEY,
        EntityType.Builder.of(NaiwaEntity::new, MobCategory.MONSTER).sized(0.92f, 1.98f)
            .eyeHeight(1.62f).clientTrackingRange(10).noLootTable().build(NAIWA_KEY));
    public static final ResourceKey<EntityType<?>> SMOKE_NAIWA_KEY = ResourceKey.create(Registries.ENTITY_TYPE, id("smoke_naiwa"));
    public static final EntityType<SmokeNaiwaEntity> SMOKE_NAIWA = Registry.register(BuiltInRegistries.ENTITY_TYPE, SMOKE_NAIWA_KEY,
        EntityType.Builder.of(SmokeNaiwaEntity::new, MobCategory.MISC).sized(2.8f, 5.8f)
            .clientTrackingRange(10).updateInterval(20).noSummon().noSave().noLootTable().build(SMOKE_NAIWA_KEY));
    public static final ResourceKey<ParticleType<?>> NAIWA_SMOKE_KEY = ResourceKey.create(Registries.PARTICLE_TYPE, id("naiwa_smoke"));
    public static final SimpleParticleType NAIWA_SMOKE = Registry.register(BuiltInRegistries.PARTICLE_TYPE, NAIWA_SMOKE_KEY,
        new SimpleParticleType(false) {});

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(ID, path);
    }

    @Override
    public void onInitialize() {
        NaiwaSounds.register();
        NaiwaEffects.register();
        NaiwaChaos.register();
        net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents.END_LEVEL_TICK.register(AmbushSequence::tick);
        net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents.END_LEVEL_TICK.register(SmokeFigure::tickLevel);
        FabricDefaultAttributeRegistry.register(NAIWA, NaiwaEntity.createAttributes());
        var fire = net.fabricmc.fabric.api.registry.FlammableBlockRegistry.getDefaultInstance();
        for (var variant : Variant.values()) {
            Block rock = variant.material;
            String name = variant.id;
            var key = ResourceKey.create(Registries.BLOCK, id(name + "_naiwa"));
            var properties = BlockBehaviour.Properties.ofFullCopy(rock)
                .overrideLootTable(rock.getLootTable()).setId(key);
            Block block;
            if (variant == Variant.AIR) {
                AIR_FACE = new AirMimicBlock(BlockBehaviour.Properties.of().setId(key).noCollision()
                    .noOcclusion().instabreak().noLootTable().noTerrainParticles());
                block = AIR_FACE;
            } else if (variant.isLeaf()) {
                var leaf = new LeafMimicBlock(properties, variant);
                LEAVES.put(rock, leaf);
                block = leaf;
            } else {
                MimicBlock mimic = variant.isLog() ? new LogMimicBlock(properties, variant)
                    : variant == Variant.GRASS ? new GrassMimicBlock(properties) : new MimicBlock(properties, variant);
                MIMICS.put(rock, mimic);
                block = mimic;
            }
            Registry.register(BuiltInRegistries.BLOCK, key, block);
            if (variant.isLog()) fire.add(block, 5, 5);
            if (variant.isLeaf()) fire.add(block, 30, 60);
            var itemKey = ResourceKey.create(Registries.ITEM, id(name + "_naiwa"));
            Registry.register(BuiltInRegistries.ITEM, itemKey,
                new BlockItem(block, new Item.Properties().setId(itemKey).useBlockDescriptionPrefix()));
            var eggKey = ResourceKey.create(Registries.ITEM, id(name + "_naiwa_spawn_egg"));
            // Use the same persisted Fabric attachment as a woken Naiwa, including
            // when vanilla transfers the egg's entity data into a spawner.
            var attachments = new CompoundTag();
            attachments.putString(id("rock").toString(), name);
            // Eggs have no biome to sample. They carry the original grass tuft;
            // wild mimics choose their crown at the place where they wake.
            if (variant == Variant.GRASS) {
                attachments.putString(id("crown").toString(), GrassCrown.SHORT_GRASS.id);
                attachments.putInt(id("grass_color").toString(), GrassCrown.DEFAULT_COLOR);
            }
            var data = new CompoundTag();
            data.put("fabric:attachments", attachments);
            var egg = new SpawnEggItem(new Item.Properties().setId(eggKey).spawnEgg(NAIWA)
                .component(DataComponents.ENTITY_DATA, TypedEntityData.of(NAIWA, data)));
            EGGS.put(rock, Registry.register(BuiltInRegistries.ITEM, eggKey, egg));
        }
        Registry.register(BuiltInRegistries.CREATIVE_MODE_TAB, TAB, FabricCreativeModeTab.builder()
            .title(Component.translatable("itemGroup.naiwadiversity.variants"))
            .icon(() -> new ItemStack(EGGS.get(Blocks.STONE))).build());
        CreativeModeTabEvents.modifyOutputEvent(TAB).register(output -> {
            MIMICS.values().forEach(output::accept);
            LEAVES.values().forEach(output::accept);
            output.accept(AIR_FACE);
            EGGS.values().forEach(output::accept);
        });
        ServerChunkEvents.CHUNK_LOAD.register(NaiwaDiversity::generate);
        UseBlockCallback.EVENT.register(LogMimicBlock::stripWhileSneaking);
    }

    static void generate(net.minecraft.server.level.ServerLevel level,
                         net.minecraft.world.level.chunk.LevelChunk chunk, boolean generated) {
        if (!generated || !level.dimension().equals(net.minecraft.world.level.Level.OVERWORLD)) return;
        if (!chunk.getAllReferences().isEmpty() || chunk.getAllStarts().values().stream().anyMatch(s -> s.isValid())) return;
        RockGeneration.generate(level, chunk);
        GrassGeneration.generate(level, chunk);
        IceGeneration.generate(level, chunk);
    }
}
