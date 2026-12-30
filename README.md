# 奶蛙变种 · NaiwaDiversity

**Minecraft Java 26.3 · Fabric · 版本 1.0.0**

基于 [CreeperDiversity 0.5.3](https://github.com/carboxylaserubp-bit/CreeperDiversity-Test) 的独立同人分支：37 种方块拟态与世界生成规则全部保留，但潜伏在方块里的不再是苦力怕，而是 **高精度 Minecraft 体素化奶蛙**。当你靠近拟态方块时，方块内先传出回响笑声，随后破块张臂跃出，表演完整的 14 秒「奶蛙捧腹大笑」标准动画，最终引发笑声大爆炸、召唤约 5 格高的**巨型烟雾奶蛙**，并让附近玩家与生物陷入「齐齐哈尔」连锁狂笑。

本项目使用独立 mod id `naiwadiversity`，所有方块、物品、实体、音效与资源路径均不与原版 CreeperDiversity 冲突。

---

## 游戏内实机截图（Minecraft 26.3）

![Minecraft 26.3 实机预览：待机、仰头狂笑、深低头捧腹与双手捂头](docs/ingame-showcase.png)

### 巨型烟雾奶蛙（大笑终爆实机）

![Minecraft 26.3 实机：大笑终爆后由原版烟雾粒子组成的巨型烟雾奶蛙](docs/ingame/05_giant_smoke_naiwa.png)

<details>
<summary>点击展开单张高清实机截图（4 组关键姿态）</summary>

| 石头奶蛙 · 待机（3D 像素绿蛙眼 + 五指三趾） | 砂岩奶蛙 · 仰头露齿狂笑 |
| --- | --- |
| ![石头奶蛙待机实机](docs/ingame/01_idle_stone.png) | ![砂岩奶蛙大笑实机](docs/ingame/02_laugh_sandstone.png) |

| 砂岩奶蛙 · 深低头捧腹大笑 | 石头奶蛙 · 双手捂头大笑 |
| --- | --- |
| ![深低头捧腹实机](docs/ingame/03_bow_laugh.png) | ![双手捂头实机](docs/ingame/04_headhold_laugh.png) |

</details>

---

## 高精度体素模型与 37 种材质配色

模型采用 **1/36 格高精度体素网格** + **统一平滑并集（`smin`）SDF 建形** + **纯平面体素法线** + **双四元数平滑蒙皮（DQS）与双骨掌心约束 IK**，在严格还原真实网络奶蛙三视图比例与细节的同时，完全契合 Minecraft 的像素体素风格：

- **三视图精准比例**：小巧圆头（约为腹宽 37%）、无颈顺滑前倾背臀、低位下垂大肚皮、均衡前后厚度与蛋形胯腿平滑过渡。
- **立体五官细节**：头顶两侧 3D 阶梯像素凸绿蛙眼（待机/眨眼/眯眼大笑动态切换），配 36×28 像素大嘴（白牙 + 粉舌 + 深色口腔）。
- **精细四肢与自然屈肘**：1/48 格五指体素手掌配合 ~112° 自然屈肘贴腹动作（全 280 刻无穿腹、无拉丝），1/44 格粗腿细踝与三趾蛙脚 + 脚后跟平衡。
- **37 种方块材质与头饰**：全 37 种变种均配备独立的 512×512 像素抖动贴图（`textures/entity/naiwa_loft/*.png`）；草方块变种戴草芽（雪天换白雪帽），原木变种头侧保留绿叶。

![正面 / 3/4 屈肘 / 纯侧面 / 纯背面四视图](docs/naiwa-model-preview.png)

![标准 14 秒大笑动画关键姿态](docs/naiwa-laugh-poses.png)

![五官、大笑白牙粉舌、五指手掌与三趾蛙脚细节特写](docs/naiwa-detail-zoom.png)

![37 种方块材质配色一览](docs/naiwa-color-variants.png)

---

## 核心玩法与特性

| 项目 | 原版 CreeperDiversity 0.5.3 | 奶蛙变种 NaiwaDiversity |
| --- | --- | --- |
| 唤醒后的实体 | 原版 `minecraft:creeper` | 自定义 `naiwadiversity:naiwa` + `smoke_naiwa` |
| 破块前兆 | 直接破块现身 | 先在块内传出 36 刻回响笑声与音符，随后破块张臂跃出（`LEAP`） |
| 现身演出 | 引信嘶嘶声、破坏地形爆炸 | 14 秒（280 刻）标准捧腹大笑 + 原声录音 + 终爆召唤巨型烟雾奶蛙 |
| 伤害与状态 | 地形爆炸伤害 | 非破地形笑声大爆炸、无视护甲笑声伤害（死亡提示「你笑死了」）、「齐齐哈尔」与「努力绷住」绷住值循环 |
| 周围生物联动 | 无 | 6 格内生物按体型进入爆笑姿态，并在 3 格内连锁传染 |
| 遇水驯服 | 无 | 跃出或大笑期间**接触水**立刻冷静，冒爱心变成跟随玩家的友善奶蛙 |
| 方块与刷怪蛋 ID | `<材料>_creeper` | `<材料>_naiwa`（37 方块 + 37 刷怪蛋） |
| 拟态方块脸 | 原版苦力怕脸 | 原创淡雅六色调奶蛙微脸 |
| 世界生成与交互 | 原有规则 | 完全保留（难度分级、树冠落叶预警、原木去皮、精准采集等） |

### 1. 伏击、大笑与终爆流程

1. **破块前兆（36 刻 / 1.8 秒）**：生存玩家接近拟态方块后，方块先持续传出回响笑声（`entity.naiwa.lingering`）与音符粒子，随后破块并播放短笑声。
2. **张臂跃出（`LEAP`，24 刻）**：奶蛙双臂张开露出五指与大嘴，向前跃出拟态方块。
3. **14 秒标准捧腹大笑（`LAUGH`，280 刻）**：完整复刻 422 帧 / 30fps 的经典时间轴——仰头眯眼大笑、深低头捧腹、双手捂头、睁绿眼露齿狂笑、向后倒地仰躺；期间播放原声大笑（`entity.naiwa.laugh`），并周期性轻推 5 格内的生存玩家。
4. **笑声大爆炸与巨型烟雾奶蛙**：280 刻大笑结束时原地触发不破坏地形的笑声爆炸（6 格范围伤害与击退），并在爆炸中心用原版烟雾粒子实时拼出约 5 格高的**巨型烟雾奶蛙**，持续大笑后缓缓消散。
5. **遇水冷静成宠**：只要在跃出或大笑阶段让奶蛙接触到水，它会立刻停止大笑、冒出爱心并切换为友善模式（`NORMAL`），此后温和跟随触发它的玩家。

### 2. 「齐齐哈尔」与「努力绷住」绷住值系统

- 被大笑终爆波及的玩家会获得 **5 秒「齐齐哈尔」**效果（大幅减速定身并持续大笑），同时增加**绷住值**（屏幕顶部 Boss 血条显示）。
- 「齐齐哈尔」结束时扣除 3 点（1.5 颗心）无视护甲的笑声伤害（若致死则播报 **「你笑死了」**），并转入 **8 秒「努力绷住」**状态，期间绷住值持续上升。
- 平时不处于绷住状态时，100 以下的绷住值会缓慢自然消退；一旦超过 **100**，玩家会间歇性破防再次强制触发「齐齐哈尔」。

### 3. 支持的全部 37 种方块变种

- **10 种岩石**：石头、花岗岩、安山岩、闪长岩、砂岩、红砂岩、方解石、深板岩、凝灰岩、滴水石块
- **草地与 10 种原木**：草方块（带草芽/雪帽）、橡木、云杉、白桦、丛林、金合欢、深色橡木、红树、樱花、苍白橡木、杨木
- **14 种树叶**：橡树、云杉、白桦、丛林、金合欢、深色橡树、红树、樱花、苍白橡树、红/橙/黄杨树、杜鹃、盛开的杜鹃
- **2 种特殊方块**：浮冰、空气脸

---

## 快速安装与试玩

**环境要求**：Minecraft Java **26.3** · Java **25** · Fabric Loader **0.20.1** · Fabric API **0.170.0+26.3**

1. 从本仓库 [Releases](../../releases) 下载 `naiwadiversity-1.0.0+26.3.jar`，与 Fabric API 一同放入 `mods` 目录（联机时客户端与服务端均需安装）。
2. 在开启作弊的世界中执行以下命令布置方块，切换生存模式从西侧靠近即可体验完整伏击与大笑流程：

```mcfunction
/setblock ~4 ~ ~ minecraft:stone
/setblock ~4 ~1 ~ naiwadiversity:stone_naiwa[facing=west]
```

也可以在创造模式物品栏的 **「奶蛙变种」** 分类直接拿取全部 37 种拟态方块与刷怪蛋，或使用 `/give @s naiwadiversity:sandstone_naiwa_spawn_egg`。想驯服它只需在它大笑时倒一桶水即可！

---

## 从源码构建与验证

构建脚本采用离线直编方案：读取本机 Prism Launcher 的版本元数据与依赖 jar，使用 JDK 25 直接编译打包，无需 Gradle。

```powershell
# 构建 mod JAR -> build/libs/naiwadiversity-1.0.0+26.3.jar
./build.ps1 -Prism '<PrismLauncher路径>' -Jdk '<JDK25路径>' -Api '<FabricAPI路径>'

# 构建并运行 GameTestServer 全量自动化测试
./build.ps1 -Prism '<PrismLauncher路径>' -Jdk '<JDK25路径>' -Api '<FabricAPI路径>' -Test

# 启动真实 Minecraft 26.3 客户端自动截取实机验收图
./tools/showcase/run_showcase.ps1
```

### 重新生成体素模型与贴图

```powershell
python tools/loft_model.py --deploy   # 生成并部署 loft_naiwa.bin、37 张像素贴图与 LoftNaiwaSpec.java
python tools/loft_sim.py              # 离线渲染四视图/大笑姿态/细节特写，并运行拉丝与穿腹自动检测
```

---

## 素材与开源声明

- **代码与玩法基础**：基于 [carboxylaserubp-bit/CreeperDiversity-Test](https://github.com/carboxylaserubp-bit/CreeperDiversity-Test) 0.5.3 的独立二创分支，原项目灵感来自 Alan Becker 的 Creeper Clan 与暮色森林。
- **高精度体素奶蛙模型与贴图**：由本项目 [tools/loft_model.py](tools/loft_model.py) 原创程序化生成，不含官方动画或商业模型文件。
- **奶蛙大笑音效**：`tools/sounds/naiwa_laugh.ogg` 转码自第三方开源桌宠 [yugh6/Naiwa](https://github.com/yugh6/Naiwa)（PolyForm Noncommercial License 1.0.0，仅限非商业用途），详见 [tools/sounds/NAIWA-LAUGH-CREDITS.txt](tools/sounds/NAIWA-LAUGH-CREDITS.txt)。
- **形象说明**：「奶蛙」是网友基于「奶龙」二次创作的网络迷因形象，本项目为非官方、非商业性质的 Minecraft 同人模组。
