package dev.naiwadiversity.client;

import dev.naiwadiversity.NaiwaDiversity;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.particle.v1.ParticleProviderRegistry;
import net.fabricmc.fabric.api.client.particle.v1.ParticleProviderRegistry.PendingParticleProvider;
import net.fabricmc.fabric.api.client.rendering.v1.EntityRendererRegistry;
import net.minecraft.core.particles.SimpleParticleType;

public final class NaiwaClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        EntityRendererRegistry.register(NaiwaDiversity.NAIWA, NaiwaRenderer::new);
        EntityRendererRegistry.register(NaiwaDiversity.SMOKE_NAIWA, SmokeNaiwaRenderer::new);
        SmokeNaiwaParticles.init();
        ParticleProviderRegistry.getInstance().register(NaiwaDiversity.NAIWA_SMOKE,
            (PendingParticleProvider<SimpleParticleType>) sprites ->
                (type, level, x, y, z, vx, vy, vz, random) -> new NaiwaSmokeParticle(level, x, y, z, vx, vy, vz, sprites));
    }
}
