package dev.naiwadiversity.client.mixin;

import dev.naiwadiversity.NaiwaEffects;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import org.joml.Matrix4f;
import org.joml.Quaternionf;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Camera.class)
abstract class CameraMixin {
    private static boolean naiwa$loggedShake;

    @Inject(method = "getViewRotationMatrix(Lorg/joml/Matrix4f;)Lorg/joml/Matrix4f;", at = @At("RETURN"))
    private void naiwaCameraLaugh(Matrix4f target, CallbackInfoReturnable<Matrix4f> cir) {
        LocalPlayer player = Minecraft.getInstance().player;
        if (player == null || !NaiwaEffects.isQiqihar(player)) return;
        float t = System.currentTimeMillis() * 0.012f;
        float pitch = (float) (Math.sin(t * 3.3) * 5.5 + Math.sin(t * 8.1) * 1.5) * 0.0174533f;
        float yaw = (float) (Math.sin(t * 2.4) * 5.0) * 0.0174533f;
        float roll = (float) (Math.sin(t * 2.9) * 7.0) * 0.0174533f;
        cir.getReturnValue().mul(new Matrix4f().rotation(new Quaternionf().rotationYXZ(yaw, pitch, roll)));
        if (!naiwa$loggedShake) {
            naiwa$loggedShake = true;
            System.out.println("QIQIHAR CAMERA SHAKE HOOK ACTIVE");
        }
    }
}
