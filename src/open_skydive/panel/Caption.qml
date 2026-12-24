import QtQuick

Window {
    id: root

    property string text: ""
    property bool shown: false

    readonly property int maxWidth: 320
    readonly property int padX: 14
    readonly property int padY: 9
    readonly property int dotSize: 6
    readonly property int dotGap: 8

    visible: shown && text.length > 0
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
        | Qt.WindowTransparentForInput
    color: "transparent"
    width: label.width + 2 * padX + dotSize + dotGap
    height: label.height + 2 * padY

    Rectangle {
        anchors.fill: parent
        anchors.margins: -1
        anchors.topMargin: 0
        anchors.bottomMargin: -2
        radius: 17
        color: "#4005030f"
    }

    Rectangle {
        objectName: "caption"
        anchors.fill: parent
        radius: 16
        color: "#e6161130"
        border.color: "#809a86ff"
        border.width: 1

        Rectangle {
            id: dot
            x: root.padX
            anchors.verticalCenter: label.verticalCenter
            width: root.dotSize
            height: root.dotSize
            radius: width / 2
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#7c5cff" }
                GradientStop { position: 1.0; color: "#22d3ee" }
            }
        }

        Text {
            id: label
            objectName: "captionText"
            x: root.padX + root.dotSize + root.dotGap
            y: root.padY
            width: Math.min(implicitWidth, root.maxWidth - 2 * root.padX - root.dotSize - root.dotGap)
            text: root.text
            color: "#f4f1ff"
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
    }
}
