package dev.naiwadiversity;

import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.sounds.SoundEvent;

public final class NaiwaSounds {
    public static final SoundEvent LINGER = register("entity.naiwa.lingering");
    public static final SoundEvent SHORT = register("entity.naiwa.short");
    public static final SoundEvent LAUGH = register("entity.naiwa.laugh");

    private NaiwaSounds() {}

    private static SoundEvent register(String path) {
        var id = NaiwaDiversity.id(path);
        return Registry.register(BuiltInRegistries.SOUND_EVENT, id, SoundEvent.createVariableRangeEvent(id));
    }

    static void register() {}
}
