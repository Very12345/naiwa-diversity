package dev.naiwadiversity.client;

import com.mojang.math.Axis;
import dev.naiwadiversity.GrassCrown;
import dev.naiwadiversity.NaiwaDiversity;
import dev.naiwadiversity.NaiwaEntity;
import java.util.List;
import java.util.Map;
import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.resources.Identifier;

/** Renders the continuous smooth pear mesh via custom geometry quads. */
public final class NaiwaRenderer extends MobRenderer<NaiwaEntity, NaiwaRenderState, NaiwaRenderer.HolderModel> {
    private final VoxelNaiwaModel.MeshBuffer mesh = new VoxelNaiwaModel.MeshBuffer(12000);

    /** Empty ModelPart holder: super.submit handles nametag/shadow without drawing box geometry. */
    public static final class HolderModel extends EntityModel<NaiwaRenderState> {
        public HolderModel() {
            super(new ModelPart(List.of(), Map.of()));
        }

        @Override
        public void setupAnim(NaiwaRenderState state) {}
    }

    public NaiwaRenderer(EntityRendererProvider.Context context) {
        super(context, new HolderModel(), 0.6f);
    }

    @Override
    public NaiwaRenderState createRenderState() {
        return new NaiwaRenderState();
    }

    @Override
    public void extractRenderState(NaiwaEntity entity, NaiwaRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.behaviour = entity.getBehaviour();
        state.laughTicks = entity.getLaughTicks() + (state.behaviour == NaiwaEntity.LAUGH ? partialTick : 0f);
        state.skin = ((AttachmentTarget) entity).getAttachedOrElse(NaiwaDiversity.SKIN, "");
        state.crown = ((AttachmentTarget) entity).getAttachedOrElse(NaiwaDiversity.CROWN, "");
        state.grassColor = ((AttachmentTarget) entity).getAttachedOrElse(NaiwaDiversity.GRASS_COLOR, GrassCrown.DEFAULT_COLOR);
    }

    @Override
    public void submit(NaiwaRenderState state, PoseStack poseStack, SubmitNodeCollector collector, CameraRenderState camera) {
        poseStack.pushPose();
        float s = state.scale <= 0f ? 1f : state.scale;
        poseStack.scale(s, s, s);
        // setupRotations applies rotateY(180 - bodyRot); extra 180 makes local +Z the facing direction.
        setupRotations(state, poseStack, state.bodyRot, s);
        poseStack.rotateDegrees(Axis.YP, 180.0f);

        VoxelNaiwaModel.buildNaiwa(mesh, state.behaviour, state.laughTicks, state.ageInTicks,
                state.yRot, state.xRot, state.walkAnimationPos, state.walkAnimationSpeed,
                state.skin, state.crown, state.grassColor);
        RenderType rt = RenderTypes.entityCutout(VoxelNaiwaModel.textureForSkin(state.skin));
        int overlay = getOverlayCoords(state, getWhiteOverlayProgress(state));
        int light = state.lightCoords;
        int vc = mesh.vertexCount;
        final float[] verts = java.util.Arrays.copyOf(mesh.verts, vc * VoxelNaiwaModel.MeshBuffer.STRIDE);
        final int[] colors = java.util.Arrays.copyOf(mesh.colors, vc);
        int stride = VoxelNaiwaModel.MeshBuffer.STRIDE;
        collector.submitCustomGeometry(poseStack, rt, (pose, consumer) -> {
            for (int i = 0; i < vc; i++) {
                int b = i * stride;
                consumer.addVertex(pose, verts[b], verts[b + 1], verts[b + 2])
                    .setColor(colors[i])
                    .setUv(verts[b + 6], verts[b + 7])
                    .setOverlay(overlay)
                    .setLight(light)
                    .setNormal(pose, verts[b + 3], verts[b + 4], verts[b + 5]);
            }
        });
        poseStack.popPose();
        super.submit(state, poseStack, collector, camera);
    }

    @Override
    public Identifier getTextureLocation(NaiwaRenderState state) {
        return VoxelNaiwaModel.textureForSkin(state.skin);
    }
}
