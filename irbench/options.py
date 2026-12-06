"""How each graphics option is shown in the window: a friendly name, its group, and the control to use.
Kinds: ("switch",) 0/1; ("choice", [labels], [values]) a row of buttons; ("slider", min, max, step);
("number",) a free entry box. Options not listed here go to Advanced as a number box."""

LMH = ["Low", "Medium", "High"]
OLMH = ["Off", "Low", "Medium", "High"]
RES = ["512", "1024", "2048", "4096", "8192"]

GROUPS = ["Cars & mirrors", "Track & world", "Shadows & lights", "Effects & image", "Performance", "Advanced"]


def ch(labels, values=None):
    return ("choice", labels, [str(v) for v in (values if values is not None else range(len(labels)))])


SW = ("switch",)
NUM = ("number",)

OPTIONS = {
    # ---- cars & mirrors
    "MaxCarsToDraw": ("Cars drawn", "Cars & mirrors", ("slider", 10, 64, 1), "Most cars drawn on screen at once. Big CPU cost."),
    "MaxCarsToDrawInMirrors": ("Cars in mirrors", "Cars & mirrors", ("slider", 4, 64, 1), "Most cars drawn in each mirror."),
    "MaxCockpitMirrors": ("Cockpit mirrors", "Cars & mirrors", ("slider", 0, 4, 1), "How many of the car's mirrors are drawn."),
    "VirtualMirrors": ("Virtual mirror", "Cars & mirrors", SW, "On-screen rear-view mirror."),
    "MirrorDetail": ("Mirror detail", "Cars & mirrors", ch(["Low", "High"]), "Scenery detail shown in mirrors."),
    "HeadlightsInMirrors": ("Headlights in mirrors", "Cars & mirrors", SW, "Headlights light the track in mirrors."),
    "CarDetail": ("Car detail", "Cars & mirrors", ch(LMH), "Model detail of other cars."),
    "CarPaint2048x2048": ("Car paint resolution", "Cars & mirrors", ch(["1024", "2048"]), "Texture size of car paint schemes."),
    "CacheSwap3HighResCars": ("Sharper nearby cars", "Cars & mirrors", SW, "Swap in higher-res textures for the nearest cars."),
    "DriverHands": ("Driver hands", "Cars & mirrors", SW, "Show the driver's hands."),
    "SteeringWheel": ("Steering wheel", "Cars & mirrors", ch(["Hide", "Show", "Fixed", "If display"]), "Show the in-car steering wheel."),
    "HideCockpitObstructions": ("Hide cockpit parts", "Cars & mirrors", ch(["Nothing", "Halo", "Pillars", "All"]), "Hide the halo, A-pillars or roll cage."),
    "ReduceCockpitFlicker": ("Reduce cockpit flicker", "Cars & mirrors", SW, ""),
    # ---- track & world
    "ObjectDetail": ("Object detail", "Track & world", ch(LMH), "Trackside objects. High costs about 2 fps on the reference PC."),
    "GrandstandDetail": ("Grandstand detail", "Track & world", ch(LMH), ""),
    "WeekendDetail": ("Event detail", "Track & world", ch(LMH), "Race-weekend extras like tents and trucks."),
    "CrowdDetail": ("Crowd", "Track & world", ch(OLMH), ""),
    "PitObjectDetail": ("Pit objects", "Track & world", ch(OLMH), ""),
    "MaxPitObjsToDraw": ("Pit objects drawn", "Track & world", ("slider", 0, 192, 1), ""),
    "MaxPitObjsToDrawInMirrors": ("Pit objects in mirrors", "Track & world", ("slider", 0, 192, 1), ""),
    "FoliageDetail": ("Grass and foliage", "Track & world", ch(OLMH), ""),
    "LowQualityTrees": ("Low quality trees", "Track & world", SW, ""),
    "TwoPassTrees": ("High quality trees", "Track & world", SW, "Draw trees in two passes for better edges."),
    "EnableSwayTrees": ("Trees sway in wind", "Track & world", SW, ""),
    "EnableTireMarks": ("Tire marks", "Track & world", SW, ""),
    "TrackDisplacementEnable": ("Track surface detail", "Track & world", SW, "Displacement shaders on the track surface."),
    # ---- shadows & lights
    "DNSMEnable": ("Night shadows", "Shadows & lights", SW, "Shadows from headlights at night. About 7 fps on the reference PC."),
    "DNSMNumLights": ("Night shadow lights", "Shadows & lights", ("slider", 0, 128, 1), "Most lights that cast shadows at night."),
    "DNSMMaxLightsPerPass": ("Night lights per pass", "Shadows & lights", ("slider", 0, 6, 1), ""),
    "DNSMFilter": ("Night shadow filter", "Shadows & lights", ch(["None", "Fetch4", "PCF4", "PCF4P", "PCF8P", "PCF16P"]), "Softness of night shadow edges."),
    "DNSMTSOsCastShadows": ("Night: objects cast shadows", "Shadows & lights", SW, ""),
    "DNSMWallsCastShadows": ("Night: walls cast shadows", "Shadows & lights", SW, ""),
    "DNSMDownsampleFirst": ("Night shadow sampling", "Shadows & lights", ch(["Per sample", "Per pixel"]), ""),
    "DNSMShadowFadeTime": ("Night shadow fade-in", "Shadows & lights", NUM, "In 100ths of a second."),
    "DynamicShadowMaps": ("Dynamic shadows (day)", "Shadows & lights", SW, "Moving shadows for cars in daylight."),
    "DynamicShadowRes": ("Dynamic shadow resolution", "Shadows & lights", ch(RES), ""),
    "DynamicShadowTrim": ("Trim small dynamic shadows", "Shadows & lights", SW, ""),
    "StaticShadowNumber": ("Static shadow maps", "Shadows & lights", ("slider", 3, 8, 1), ""),
    "StaticShadowRes": ("Static shadow resolution", "Shadows & lights", ch(RES), ""),
    "ShadowDetail": ("Shadow detail", "Shadows & lights", ch(["Fewer", "Maximum"]), ""),
    "ShadowMapType": ("Cloud shadows", "Shadows & lights", SW, "Needed for clouds and overcast skies to look right."),
    "AllowTSOSelfShadows": ("Object self-shadows", "Shadows & lights", SW, ""),
    "HeadlightLevel": ("Headlight quality", "Shadows & lights", ch(LMH), ""),
    "MonochromeHeadlights": ("White headlights", "Shadows & lights", SW, "Less banding."),
    "EnableHDR": ("HDR rendering", "Shadows & lights", SW, ""),
    "AutoExposure": ("Auto exposure", "Shadows & lights", SW, "Only with HDR on."),
    # ---- effects & image
    "ShaderQuality": ("Shader quality", "Effects & image", ch(["Low", "Medium", "High", "Max"]), ""),
    "SSAO": ("Ambient occlusion", "Effects & image", SW, ""),
    "SSRLevel": ("Screen space reflections", "Effects & image", ch(["Off", "Low res", "Full res"]), "Puddle and wet track reflections."),
    "SSRRainOnly": ("Reflections when", "Effects & image", ch(["Always", "Wet only"]), ""),
    "ParticleDetail": ("Particles", "Effects & image", ch(LMH), "Spray, smoke and dust."),
    "ParticlesFullRes": ("Full-res particles", "Effects & image", SW, ""),
    "HeatHaze": ("Heat haze", "Effects & image", SW, ""),
    "Distortion": ("Distortion", "Effects & image", SW, ""),
    "DepthOfField": ("Depth of field", "Effects & image", SW, ""),
    "MotionBlurStrength": ("Motion blur", "Effects & image", ch(["Off", "Low", "Medium", "High", "Ultra"]), ""),
    "MotionBlurDrivingCams": ("Blur in driving cameras", "Effects & image", SW, ""),
    "MotionBlurBroadcastCams": ("Blur in TV cameras", "Effects & image", SW, ""),
    "SkyRefreshRate": ("Sky update rate", "Effects & image", ch(LMH), ""),
    "AntiAliasMethod": ("Anti-aliasing", "Effects & image", ch(["None", "MSAA", "FXAA", "SMAA"]), ""),
    "MSAASamples": ("MSAA samples", "Effects & image", ch(["2x", "4x", "8x"], [2, 4, 8]), ""),
    "MSAAUseFilter": ("MSAA filter", "Effects & image", ch(["Soft", "Neutral", "Sharp", "Simple"]), ""),
    "Sharpening": ("Sharpening", "Effects & image", SW, ""),
    "SharpeningAmount": ("Sharpening amount", "Effects & image", ("slider", 10, 300, 5), ""),
    "SharpeningClamp": ("Sharpening clamp", "Effects & image", ("slider", 0, 100, 1), ""),
    "ResolutionScaling": ("Resolution scaling", "Effects & image", NUM, "0 = off. Renders lower and upscales."),
    "FSRSharpness": ("FSR sharpness", "Effects & image", NUM, ""),
    "BrightnessAdj": ("Brightness", "Effects & image", ("slider", -6, 6, 1), ""),
    "ContrastAdj": ("Contrast", "Effects & image", ("slider", -6, 6, 1), ""),
    "GammaAdj": ("Gamma", "Effects & image", ("slider", -6, 6, 1), ""),
    # ---- performance
    "LimitFrameRate": ("Frame rate limit", "Performance", SW, "Off for benchmarking."),
    "DesiredFPSLimit": ("Frame rate limit value", "Performance", ("slider", 30, 360, 1), ""),
    "VerticalSync": ("V-Sync", "Performance", SW, "Off for benchmarking."),
    "NvReflexMode": ("NVIDIA Reflex", "Performance", ch(["Off", "On", "On + Boost"]), ""),
    "MaxPreRenderedFrames": ("Pre-rendered frames", "Performance", ("slider", 0, 4, 1), ""),
    "LODMinFPSTarget": ("Dynamic detail fps target", "Performance", ("slider", 0, 240, 1), "Lowers detail when fps drops below this."),
    "OcclusionCull": ("Occlusion culling", "Performance", SW, ""),
    "ParallelSorting": ("Multithreaded sorting", "Performance", SW, ""),
    "VisibilityFrameDelay": ("Visibility check delay", "Performance", ("slider", 0, 10, 1), "Frames between visibility checks."),
    "LoadTexturesWhenDriving": ("Load textures while driving", "Performance", SW, ""),
    "ZBuffer32Bits": ("32-bit depth buffer", "Performance", SW, ""),
    "CompressedVertices": ("Compressed vertices", "Performance", SW, ""),
    "CompressTexturesCars": ("Compress car textures", "Performance", SW, "Keep on."),
    "CompressTexturesHelmets": ("Compress helmet textures", "Performance", SW, ""),
    "CompressTexturesSuits": ("Compress suit textures", "Performance", SW, ""),
}
for _k in ["LODPctDynoMax", "LODPctDynoMin", "LODPctDynoMirrorsMax", "LODPctDynoMirrorsMin",
           "LODPctMax", "LODPctMin", "LODPctMirrorsMax", "LODPctMirrorsMin"]:
    OPTIONS[_k] = (_k.replace("LODPct", "Detail % ").replace("Dyno", "dynamic ").replace("Mirrors", "mirrors ")
                   .replace("Max", "max").replace("Min", "min"), "Advanced", ("slider", 25, 500, 5), "")


def info(key):
    """(label, group, kind, note) for any option."""
    return OPTIONS.get(key, (key, "Advanced", NUM, ""))


# The main screen: the settings that change fps the most (from sweeping them one at a time on a 60-car
# night replay) plus the image-quality basics. Everything else is behind Advanced.
MAIN_LAYOUT = [
    ("CARS",),
    "MaxCarsToDraw", "MaxCarsToDrawInMirrors", "MaxCockpitMirrors", "CarDetail",
    ("SHADOWS AND LIGHTS",),
    "DNSMEnable", "DynamicShadowMaps", "ShadowDetail", "HeadlightLevel",
    ("TRACK DETAIL",),
    "ObjectDetail", "GrandstandDetail", "WeekendDetail",
    ("IMAGE",),
    "AntiAliasMethod", "MSAASamples", "ResolutionScaling", "ShaderQuality", "SSAO", "SSRLevel", "ParticleDetail",
]
MAIN = [k for k in MAIN_LAYOUT if isinstance(k, str)]
