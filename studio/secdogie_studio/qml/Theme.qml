// SecDogie Studio — "Ocean Canvas + Liquid Glass" (Tidal Coral / 潮汐珊瑚) Design Tokens.
//
// Two hand-tuned themes matching secdogie.com & SecDogie Life iOS (WCAG >= 4.5:1):
//   * Light (浅海晨光 / Morning Tide): sunlit aquamarine-turquoise coral reef canvas (#FAF7F2 base),
//     deep sea celadon-ink (#0D242B), coral cinnabar (#C15647), sea celadon (#2D6A73), amber (#B27A34).
//   * Dark  (深海夜潮 / Night Tide): abyssal pelagic coral reef canvas (#0C131C base),
//     warm pearl-white (#F4F1EA), warm coral glow (#E5826F), pelagic celadon (#6DB3BC), amber (#DFA055).
pragma Singleton
import QtQuick

QtObject {
    property bool still: false
    property bool dark: false
    property string lang: "zh"
    function t(zh, en) { return lang === "en" ? en : zh }

    // ---- Shared real-time GPU backdrop texture handle (set by Home.qml when RHI GPU active) ----
    property var oceanSource: null
    property var oceanHost: null
    property real oceanTime: 0.0
    property real oceanScroll: 0.0

    // ---- Tidal Coral core tokens ----
    readonly property color coral: dark ? "#E5826F" : "#C15647"
    readonly property color coralSoft: dark ? Qt.rgba(0.898, 0.510, 0.435, 0.20)
                                            : Qt.rgba(0.757, 0.337, 0.278, 0.14)
    readonly property color coralBorder: dark ? Qt.rgba(0.898, 0.510, 0.435, 0.46)
                                              : Qt.rgba(0.757, 0.337, 0.278, 0.38)
    readonly property color coralCard: dark ? Qt.rgba(0.16, 0.12, 0.14, 0.54)
                                            : Qt.rgba(1.00, 0.96, 0.94, 0.62)
    readonly property color celadon: dark ? "#6DB3BC" : "#2D6A73"
    readonly property color celadonSoft: dark ? Qt.rgba(0.427, 0.702, 0.737, 0.18)
                                              : Qt.rgba(0.176, 0.416, 0.451, 0.13)
    readonly property color amber: dark ? "#DFA055" : "#B27A34"
    readonly property color amberSoft: dark ? Qt.rgba(0.875, 0.627, 0.333, 0.20)
                                            : Qt.rgba(0.698, 0.478, 0.204, 0.16)
    readonly property color sage: dark ? "#7CC4A8" : "#2E6D5B"

    // ---- Optical Liquid Glass fallback film & specular rim tokens ----
    readonly property color glassFill: dark ? Qt.rgba(0.035, 0.115, 0.165, 0.46)
                                            : Qt.rgba(0.955, 0.992, 0.990, 0.46)
    readonly property color glassFillPill: dark ? Qt.rgba(0.042, 0.145, 0.200, 0.48)
                                                : Qt.rgba(0.965, 0.996, 0.994, 0.52)
    readonly property color glassFillUser: dark ? Qt.rgba(0.075, 0.215, 0.275, 0.54)
                                                : Qt.rgba(0.985, 0.998, 0.996, 0.58)
    readonly property color glassFillStrong: dark ? Qt.rgba(0.024, 0.080, 0.122, 0.90)
                                                  : Qt.rgba(0.972, 0.994, 0.992, 0.91)
    readonly property color glassRim: dark ? Qt.rgba(0.76, 0.95, 0.98, 0.34)
                                           : Qt.rgba(1.00, 1.00, 1.00, 0.76)
    readonly property color glassRimInner: dark ? Qt.rgba(1.00, 1.00, 1.00, 0.14)
                                                : Qt.rgba(0.08, 0.38, 0.46, 0.14)
    readonly property color glassHighlightTop: dark ? Qt.rgba(0.84, 0.97, 1.00, 0.24)
                                                    : Qt.rgba(1.00, 1.00, 1.00, 0.56)
    readonly property color glassHighlightBot: dark ? Qt.rgba(0.26, 0.78, 0.86, 0.14)
                                                    : Qt.rgba(0.72, 0.94, 0.92, 0.28)
    readonly property color glassWell: dark ? Qt.rgba(0.015, 0.060, 0.095, 0.42)
                                            : Qt.rgba(0.060, 0.280, 0.340, 0.09)

    // ---- Surfaces (preserving legacy token names with airy glass translucency) ----
    readonly property color ground: dark ? "#0C131C" : "#FAF7F2"      // Night Tide / Morning Tide base
    readonly property color sunk: dark ? Qt.rgba(0.025, 0.075, 0.115, 0.46)
                                       : Qt.rgba(0.900, 0.960, 0.958, 0.44)
    readonly property color panel: dark ? Qt.rgba(0.032, 0.098, 0.145, 0.62)
                                        : Qt.rgba(0.965, 0.992, 0.990, 0.66)
    readonly property color panelHi: dark ? "#122431" : "#F6FCFB"
    readonly property color card: dark ? Qt.rgba(0.032, 0.102, 0.150, 0.56)
                                       : Qt.rgba(0.965, 0.994, 0.991, 0.58)
    readonly property color inkOn: dark ? "#F4F1EA" : "#0D242B"       // pearl-white / deep lagoon-ink
    readonly property color well: tinted(inkOn, dark ? 0.085 : 0.065)
    readonly property color hairline: dark ? Qt.rgba(0.84, 0.96, 0.98, 0.16)
                                           : Qt.rgba(0.055, 0.205, 0.250, 0.13)
    readonly property color edge: tinted(inkOn, dark ? 0.28 : 0.24)
    readonly property color wash: dark ? Qt.rgba(0.84, 0.97, 1.00, 0.11)
                                       : Qt.rgba(0.06, 0.26, 0.32, 0.075)
    readonly property color press: dark ? Qt.rgba(0.84, 0.97, 1.00, 0.18)
                                        : Qt.rgba(0.06, 0.26, 0.32, 0.125)
    readonly property color text: inkOn
    readonly property color soft: dark ? "#D5E1E8" : "#183740"        // high legibility over liquid glass
    readonly property color faint: dark ? "#9FB6C2" : "#345761"       // WCAG >= 5:1 on glass tint

    // ---- Primary accent & semantic roles (preserving compat aliases) ----
    readonly property color skyBlue: celadon
    readonly property color mossGreen: sage
    readonly property color snowWhite: panelHi
    readonly property color primary: coral
    readonly property color onPrimary: dark ? "#1B0E0C" : "#FFFDF9"
    readonly property color primaryContainer: coralSoft
    readonly property color onPrimaryContainer: dark ? "#FAD8CF" : "#7B2B21"

    // ---- Companion state lights ----
    readonly property color lamp: celadon
    readonly property color calm: celadon
    readonly property color think: dark ? "#8BB4DF" : "#2D6A73"
    readonly property color warm: amber
    readonly property color sign: coral
    readonly property color good: sage
    readonly property color focus: coral

    // ---- Coral seal & inverse tokens ----
    readonly property color seal: coral
    readonly property color sealText: "#FFFDF9"
    readonly property color sealSoft: coralCard
    readonly property color inverse: dark ? "#F4F1EA" : "#0D242B"
    readonly property color inverseText: dark ? "#0C131C" : "#FFFDF9"
    readonly property color inverseSoft: dark ? "#53686F" : "#9BB0B7"
    readonly property color gold: amber

    // ---- Dot-matrix numerals & shadows ----
    readonly property color dotOn: text
    readonly property color dotOff: tinted(inkOn, 0.14)
    readonly property color shadow: dark ? Qt.rgba(0.006, 0.022, 0.042, 0.56)
                                         : Qt.rgba(0.020, 0.190, 0.240, 0.14)

    // ---- Tidal Coral mineral card glazes ----
    readonly property var glazes: ({
        "jilan":  { zh: "深海青", en: "Pelagic",     base: "#2D6A73", deep: "#133238", light: "#CBE6EA", glow: "#2D6A73" },
        "qingci": { zh: "海苔玉", en: "Sea Glass",   base: "#4D7469", deep: "#203B34", light: "#CFE6DE", glow: "#4D7469" },
        "yanzhi": { zh: "珊瑚朱", en: "Tidal Coral", base: "#C15647", deep: "#63221A", light: "#F7CFC7", glow: "#C15647" },
        "gutong": { zh: "灯塔琥珀", en: "Lantern",   base: "#B27A34", deep: "#4E3411", light: "#F6DFBE", glow: "#B27A34" },
        "dai":    { zh: "玄青潮", en: "Night Tide",  base: "#284052", deep: "#0F1D28", light: "#CBD9E4", glow: "#284052" },
        "ouhe":   { zh: "薄雾贝", en: "Shell Mist",  base: "#6B6884", deep: "#2F2D42", light: "#E2DFEE", glow: "#6B6884" },
        "zhusha": { zh: "赤珊瑚", en: "Red Coral",   base: "#C15647", deep: "#5E1E16", light: "#FAD4CA", glow: "#C15647" }
    })
    readonly property var deviceGlazes: ["yanzhi", "jilan", "qingci", "gutong", "dai", "ouhe"]
    function hash(s) {
        let h = 5381
        for (let i = 0; i < (s || "").length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0
        return h
    }
    function glazeFor(key) { return deviceGlazes[hash(key) % deviceGlazes.length] }

    function moodColor(mood) {
        switch (mood) {
        case "thinking": return think
        case "waiting": return warm
        case "signing": return sign
        default: return lamp
        }
    }
    function tinted(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }

    // ---- Typography ----
    readonly property string sans: "Google Sans"
    readonly property string displaySerif: "Newsreader Display"
    readonly property string serif: (Qt.platform.os === "osx" || Qt.platform.os === "windows") ? "Georgia" : sans
    readonly property string mono: Qt.platform.os === "windows" ? "Consolas" : (Qt.platform.os === "osx" ? "Menlo" : "monospace")
    readonly property int meta: 12
    readonly property int body: 14
    readonly property int voice: 16
    readonly property int lead: 18
    readonly property int title: 22
    readonly property int headline: 30
    readonly property int display: 40

    // ---- Shape & spacing ----
    readonly property int round: 22
    readonly property int cardRound: 20
    readonly property real cardRatio: 1.586
    readonly property int gap: 16
    readonly property int pad: 22

    // ---- Motion timings (ms) ----
    readonly property int beat: still ? 0 : 120
    readonly property int enter: still ? 120 : 240
    readonly property int exit: still ? 90 : 160
    readonly property int touch: 120
    readonly property int shuffle: still ? 0 : 420
    readonly property int whisperIn: still ? 120 : 320
    readonly property int whisperOut: still ? 400 : 1100
    readonly property real rise: still ? 0 : 12
    readonly property int breath: still ? 0 : 4200
}
