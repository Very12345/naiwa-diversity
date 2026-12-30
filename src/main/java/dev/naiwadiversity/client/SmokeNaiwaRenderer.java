package dev.naiwadiversity.client;

import com.mojang.blaze3d.vertex.PoseStack;
import dev.naiwadiversity.SmokeNaiwaEntity;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.state.level.CameraRenderState;

/** Smoke Naiwa is built from real smoke particles (SmokeNaiwaParticles); no solid/translucent model mesh. */
public final class SmokeNaiwaRenderer extends EntityRenderer<SmokeNaiwaEntity, SmokeNaiwaRenderState> {
    public SmokeNaiwaRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0f;
    }

    @Override
    public SmokeNaiwaRenderState createRenderState() {
        return new SmokeNaiwaRenderState();
    }

    @Override
    public void extractRenderState(SmokeNaiwaEntity entity, SmokeNaiwaRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.age = entity.getLifeTicks() + partialTick;
        state.yaw = entity.getYRot();
        state.alpha = 0f;
        state.shadowRadius = 0f;
        state.shadowPieces.clear();
    }

    @Override
    public boolean shouldRender(SmokeNaiwaEntity entity, Frustum cullFrustum, double camX, double camY, double camZ, float partialTick) {
        return false;
    }

    @Override
    public void submit(SmokeNaiwaRenderState state, PoseStack poseStack, SubmitNodeCollector collector, CameraRenderState camera) {
        super.submit(state, poseStack, collector, camera);
    }
}
