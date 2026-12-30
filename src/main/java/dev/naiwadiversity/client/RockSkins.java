package dev.naiwadiversity.client;

import dev.naiwadiversity.NaiwaDiversity;
import dev.naiwadiversity.Variant;
import java.util.ArrayList;
import java.util.Arrays;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.rendering.v1.BlockColorRegistry;
import net.minecraft.client.color.block.BlockTintSources;

/** Six-tone material shading shared by all dormant Naiwa camouflage blocks. */
public final class RockSkins implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        var tints = Arrays.stream(Face.LIGHT)
            .mapToObj(light -> BlockTintSources.constant(0xff000000 | light * 0x010101)).toList();
        var grass = new ArrayList<>(tints);
        grass.add(BlockTintSources.grass());
        BlockColorRegistry.register(java.util.List.of(BlockTintSources.constant(0xff000000)), NaiwaDiversity.AIR_FACE);
        for (var mimic : NaiwaDiversity.MIMICS.values())
            BlockColorRegistry.register(mimic.variant == Variant.GRASS ? grass : tints, mimic);
        for (var leaf : NaiwaDiversity.LEAVES.values()) {
            var colors = new ArrayList<>(tints);
            String name = leaf.variant.id;
            colors.add(switch (name) {
                case "oak_leaves", "acacia_leaves", "dark_oak_leaves", "jungle_leaves" -> BlockTintSources.foliage();
                default -> BlockTintSources.constant(0xff000000 | leafTint(name));
            });
            BlockColorRegistry.register(colors, leaf);
        }
    }

    static int leafTint(String leaf) {
        return switch (leaf) {
            case "spruce_leaves" -> 0x619961;
            case "birch_leaves" -> 0x80a755;
            case "mangrove_leaves" -> 0x92bf49;
            case "cherry_leaves", "pale_oak_leaves", "azalea_leaves", "flowering_azalea_leaves", "red_poplar_leaves",
                 "orange_poplar_leaves", "yellow_poplar_leaves" -> 0xffffff;
            default -> 0x77ab2f;
        };
    }
}
