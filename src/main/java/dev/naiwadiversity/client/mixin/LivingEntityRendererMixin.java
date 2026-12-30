package dev.naiwadiversity.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import dev.naiwadiversity.NaiwaDiversity;
import dev.naiwadiversity.NaiwaEffects;
import dev.naiwadiversity.client.LaughRenderData;
import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.fabricmc.fabric.api.client.rendering.v1.FabricRenderState;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.LivingEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LivingEntityRenderer.class)
abstract class LivingEntityRendererMixin {
    @Inject(method = "extractRenderState(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;F)V", at = @At("TAIL"))
    private void naiwaCaptureLaugh(LivingEntity entity, LivingEntityRenderState state, float partialTick, CallbackInfo ci) {
        String pose = "";
        if (NaiwaEffects.isQiqihar(entity)) {
            pose = "qiqihar";
        } else {
            String mobPose = ((AttachmentTarget) entity).getAttachedOrElse(NaiwaDiversity.MOB_LAUGH, "");
            if (mobPose != null) pose = mobPose;
        }
        ((FabricRenderState) state).setData(LaughRenderData.POSE, pose);
    }

    @Inject(method = "submit(Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V", at = @At("HEAD"))
    private void naiwaMobLaughSubmit(LivingEntityRenderState state, PoseStack stack,
                                     net.minecraft.client.renderer.SubmitNodeCollector collector,
                                     net.minecraft.client.renderer.state.level.CameraRenderState camera, CallbackInfo ci) {
        String pose = ((FabricRenderState) state).getData(LaughRenderData.POSE);
        if (pose == null || pose.isEmpty() || "qiqihar".equals(pose)) return;
        float phase = state.ageInTicks;
        switch (pose) {

            case "quadruped" -> naiwa$liftRot(stack, -78f + Mth.sin(phase * 0.35f) * 6f, 0f, 0.4f);
            case "crawler" -> stack.translate(0.0, 0.22 + Mth.sin(phase * 0.45f) * 0.06, 0.0);
            case "humanoid" -> naiwa$rot(stack, new org.joml.Matrix4f().rotationX((float) Math.toRadians(12f + Mth.sin(phase * 0.4f) * 6f)), 0f, 0.7f, 0f);
            default -> {}
        }
    }

    private static void naiwa$rot(PoseStack stack, org.joml.Matrix4f r, float px, float py, float pz) {
        org.joml.Matrix4f m = new org.joml.Matrix4f().translate(px, py, pz).mul(r).translate(-px, -py, -pz);
        stack.mulPose(m);
    }

    private static void naiwa$liftRot(PoseStack stack, float angleDeg, float px, float py) {
        float a = (float) Math.toRadians(angleDeg);
        org.joml.Matrix4f r = new org.joml.Matrix4f().rotationX(a);
        org.joml.Matrix4f m = new org.joml.Matrix4f().translate(px, py + 0.25f, 0f).mul(r).translate(-px, -py, 0f);
        stack.mulPose(m);
    }
}
