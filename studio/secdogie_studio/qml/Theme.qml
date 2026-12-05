// SecDogie Studio — Original "Tidal Coral" (潮汐珊瑚) Design Tokens.
//
// Two hand-tuned themes matching secdogie.com & SecDogie Life iOS (WCAG >= 4.5:1):
//   * Light (浅海晨光 / Morning Tide): warm sea-sand paper (#FAF7F2 / #FFFDF9 / #F3EDE3),
//     deep sea celadon-ink (#13252C), coral cinnabar (#C15647), sea celadon (#2D6A73), amber (#B27A34).
//   * Dark  (深海夜潮 / Night Tide): abyssal indigo-slate (#0C131C / #131B26 / #1A2433),
//     warm pearl-white (#F2EEE6), warm coral glow (#E5826F), pelagic celadon (#6DB3BC), amber (#DFA055).
pragma Singleton
import QtQuick

QtObject {
    property bool still: false
    property bool dark: false
    property string lang: "zh"
    function t(zh, en) { return lang === "en" ? en : zh }

    // ---- Tidal Coral core tokens ----
    readonly property color coral: dark ? "#E5826F" : "#C15647"
    readonly property color coralSoft: dark ? Qt.rgba(0.898, 0.510, 0.435, 0.16)
                                            : Qt.rgba(0.757, 0.337, 0.278, 0.11)
    readonly property color coralBorder: dark ? Qt.rgba(0.898, 0.510, 0.435, 0.40)
                                              : Qt.rgba(0.757, 0.337, 0.278, 0.34)
    readonly property color coralCard: dark ? "#1D1B22" : "#FFF8F5"
    readonly property color celadon: dark ? "#6DB3BC" : "#2D6A73"
    readonly property color celadonSoft: dark ? Qt.rgba(0.427, 0.702, 0.737, 0.14)
                                              : Qt.rgba(0.176, 0.416, 0.451, 0.10)
    readonly property color amber: dark ? "#DFA055" : "#B27A34"
    readonly property color amberSoft: dark ? Qt.rgba(0.875, 0.627, 0.333, 0.15)
                                            : Qt.rgba(0.698, 0.478, 0.204, 0.11)
    readonly property color sage: dark ? "#7CC4A8" : "#4D7469"

    // ---- Surfaces ----
    readonly property color ground: dark ? "#0C131C" : "#FAF7F2"      // Night Tide / Morning Tide canvas
    readonly property color sunk: dark ? "#090E15" : "#F3EDE3"        // recessed sea-sand / abyssal well
    readonly property color panel: dark ? Qt.rgba(0.075, 0.106, 0.149, 0.92)
                                        : Qt.rgba(1.000, 0.992, 0.976, 0.92)
    readonly property color panelHi: dark ? "#1A2433" : "#FFFDF9"     // elevated porcelain / deep tile
    readonly property color card: dark ? Qt.rgba(0.078, 0.114, 0.161, 0.96)
                                       : Qt.rgba(1.000, 0.992, 0.976, 0.97)
    readonly property color inkOn: dark ? "#F2EEE6" : "#13252C"       // pearl-white / deep celadon-ink
    readonly property color well: tinted(inkOn, dark ? 0.065 : 0.045)
    readonly property color hairline: dark ? Qt.rgba(0.949, 0.933, 0.902, 0.11)
                                           : Qt.rgba(0.075, 0.145, 0.173, 0.10)
    readonly property color edge: tinted(inkOn, dark ? 0.26 : 0.22)
    readonly property color wash: tinted(inkOn, dark ? 0.07 : 0.05)
    readonly property color press: tinted(inkOn, dark ? 0.12 : 0.09)
    readonly property color text: inkOn
    readonly property color soft: dark ? "#C6D0D8" : "#2E4851"        // WCAG >= 7.5:1
    readonly property color faint: dark ? "#8FA1AE" : "#53686F"       // WCAG >= 5.1:1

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
    readonly property color inverse: dark ? "#F2EEE6" : "#13252C"
    readonly property color inverseText: dark ? "#0C131C" : "#FFFDF9"
    readonly property color inverseSoft: dark ? "#53686F" : "#9BB0B7"
    readonly property color gold: amber

    // ---- Dot-matrix numerals & shadows ----
    readonly property color dotOn: text
    readonly property color dotOff: tinted(inkOn, 0.12)
    readonly property color shadow: dark ? Qt.rgba(0.02, 0.04, 0.08, 0.56)
                                         : Qt.rgba(0.075, 0.145, 0.173, 0.09)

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
    readonly property int cardRound: 18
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
