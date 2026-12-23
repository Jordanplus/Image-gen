"""GUI 的選項與提示詞（FLUX 3：寫完整畫面，只寫看得到的東西，不用比喻）。"""

CHARACTER = ("a fictional East Asian woman in her early thirties with a round-oval face, soft full cheeks, "
             "dark brown eyes, softly arched natural brows, a small mole under the outer corner of her left eye, "
             "and wavy black hair cut to the shoulders with a side part")

OUTFITS = {
    "shirt": dict(label="白襯衫牛仔褲・老街",
                  text="She wears a white cotton button-up shirt with rolled sleeves, straight blue jeans and white sneakers.",
                  scene="A quiet old street in Tainan with red brick walls, wooden shutters and potted plants."),
    "trench": dict(label="風衣圍巾・秋天公園",
                   text="She wears a beige trench coat over a cream knit sweater, a grey wool scarf, dark trousers and ankle boots.",
                   scene="A park path covered in fallen yellow ginkgo leaves, with trees on both sides."),
    "hiking": dict(label="登山外套・高山步道",
                   text="She wears a red waterproof hiking jacket, grey hiking trousers, hiking boots and a small backpack.",
                   scene="A rocky mountain trail above the clouds, with green ridges in the distance."),
    "suit": dict(label="深藍西裝・辦公大樓",
                 text="She wears a tailored navy blue suit with matching trousers, a white blouse and black leather shoes.",
                 scene="The bright lobby of a modern office building with stone floors and tall glass windows."),
    "sweater": dict(label="毛衣長裙・咖啡館",
                    text="She wears a chunky oatmeal turtleneck sweater, a long brown pleated skirt and leather loafers.",
                    scene="A small cafe with wooden tables, a coffee cup, bookshelves and a large window."),
    "running": dict(label="運動外套・河濱",
                    text="She wears a teal zip-up running jacket, black running trousers and running shoes.",
                    scene="A riverside path with grass, a bridge and city buildings in the background."),
    "hanfu": dict(label="明制漢服・園林",
                  text="She wears a Ming dynasty style hanfu: a pale blue long-sleeved jacket with a standing collar and a dark navy pleated horse-face skirt with gold woven trim.",
                  scene="A classical Suzhou garden with white walls, a moon gate, bamboo and a pond."),
}
POSES = {
    "stand": dict(label="自然站姿", text="She stands relaxed with her arms at her sides, looking at the camera with a gentle smile."),
    "walk": dict(label="走路", text="She is walking towards the camera in mid-step, looking slightly to one side."),
    "sit": dict(label="坐著", text="She sits upright on a seat, hands resting in her lap, looking at the camera."),
    "back": dict(label="回頭", text="She has turned her head back over one shoulder to look at the camera."),
    "pocket": dict(label="手插口袋", text="She stands with one hand in her pocket, looking at the camera with a calm expression."),
    "laugh": dict(label="開懷笑", text="She is laughing with her eyes narrowed, looking past the camera."),
}
FRAMINGS = {
    "full": dict(label="全身", text="Full-length photograph showing her whole body from head to shoes"),
    "knee": dict(label="七分身", text="Three-quarter length photograph showing her from head to knees"),
    "waist": dict(label="半身", text="Waist-up photograph"),
    "head": dict(label="頭肩", text="Head-and-shoulders portrait photograph"),
}
LIGHTS = {
    "daylight": dict(label="自然日光", text="Soft natural daylight, neutral colours."),
    "sunset": dict(label="夕陽暖光", text="Low warm evening sunlight from one side, long shadows."),
    "overcast": dict(label="陰天冷調", text="Overcast sky, even cool light, muted colours."),
    "night": dict(label="夜晚燈光", text="Night time, lit by warm lamps nearby, dark background."),
}


def build_prompt(outfit, pose, framing, light, n_refs, custom=None):
    """n_refs＝參考圖張數（0＝純文字）。custom＝使用者自己寫的畫面描述，有參考圖時仍會補上同一個人的說明。"""
    refs = "" if not n_refs else ("image 1" if n_refs == 1 else
                                  "images " + ", ".join(str(i) for i in range(1, n_refs)) + f" and {n_refs}")
    keep = f" Her face, facial features, age and hairstyle are identical to {refs}." if refs else ""
    if custom:
        # 頁面上看到的就是完整提示詞；已經寫到參考圖就不重複補
        return custom if not refs or refs in custom else f"The same woman shown in {refs}. {custom}{keep}"
    who = f"the same woman shown in {refs}, {CHARACTER}" if refs else CHARACTER
    o = OUTFITS[outfit]
    return (f"{FRAMINGS[framing]['text']} of {who}. {o['text']} {POSES[pose]['text']} {o['scene']} "
            f"{LIGHTS[light]['text']} Realistic photo taken with a real camera, natural skin texture, sharp focus on the face.{keep}")
