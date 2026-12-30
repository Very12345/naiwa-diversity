package dev.naiwadiversity.client.mixin;

import dev.naiwadiversity.client.LaughRenderData;
import net.fabricmc.fabric.api.client.rendering.v1.FabricRenderState;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.util.Mth;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(PlayerModel.class)
abstract class PlayerModelMixin extends HumanoidModel<AvatarRenderState> {
    protected PlayerModelMixin(ModelPart root) {
        super(root);
    }

    @Inject(method = "setupAnim(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;)V", at = @At("TAIL"))
    private void naiwaPlayerLaughPose(AvatarRenderState state, CallbackInfo ci) {
        String pose = ((FabricRenderState) state).getData(LaughRenderData.POSE);
        if (!"qiqihar".equals(pose)) return;
        float t = state.ageInTicks;
        float jig = Mth.sin(t * 1.3f);
        body.xRot = -0.22f + Mth.sin(t * 0.7f) * 0.10f;
        head.xRot = -0.55f + Mth.sin(t * 1.1f) * 0.14f;
        head.zRot = Mth.sin(t * 0.9f) * 0.14f;
        rightArm.xRot = -0.85f + jig * 0.12f;
        leftArm.xRot = -0.85f - jig * 0.12f;
        rightArm.zRot = -0.30f;
        leftArm.zRot = 0.30f;
    }
}
