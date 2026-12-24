import QtQuick

Window {
    id: root

    property var notices: []
    property var steps: []
    property bool showSteps: false
    property bool shown: false

    readonly property int noticeWidth: 320
    readonly property int margin: 12
    readonly property int gap: 8
    readonly property int padding: 14
    property int motionMs: 220
    readonly property var stepOpacity: ({ "playing": 1, "queued": 0.78, "failed": 1, "done": 0.45, "stopped": 0.45 })
    readonly property color glass: "#d1161130"
    readonly property color glassBorder: "#449a86ff"
    readonly property color violet: "#7c5cff"
    readonly property color cyan: "#22d3ee"
    readonly property color rose: "#fb7185"
    readonly property color ink: "#f4f1ff"
    readonly property color failedText: "#ff9b8f"

    function indexOfStep(stepId) {
        for (var i = 0; i < stepModel.count; i++)
            if (stepModel.get(i).stepId === stepId)
                return i
        return -1
    }

    function syncSteps() {
        var wanted = showSteps ? steps : []
        var ids = wanted.map(function (step) { return step.id })
        for (var i = stepModel.count - 1; i >= 0; i--)
            if (ids.indexOf(stepModel.get(i).stepId) < 0)
                stepModel.remove(i)
        for (var j = 0; j < wanted.length; j++) {
            var step = wanted[j]
            var found = indexOfStep(step.id)
            if (found < 0) {
                stepModel.insert(j, { "stepId": step.id, "stepLabel": step.label, "stepState": step.state })
                continue
            }
            if (found !== j)
                stepModel.move(found, j, 1)
            stepModel.setProperty(j, "stepLabel", step.label)
            stepModel.setProperty(j, "stepState", step.state)
        }
    }

    onStepsChanged: syncSteps()
    onShowStepsChanged: syncSteps()

    visible: shown && (notices.length > 0 || stepModel.count > 0)
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
        | Qt.WindowTransparentForInput
    color: "transparent"
    width: noticeWidth + 2 * margin
    height: Math.max(stack.implicitHeight + 2 * margin, 1)

    ListModel {
        id: stepModel
    }

    component Bubble: Rectangle {
        id: bubble
        property alias text: label.text
        property alias weight: label.font.weight
        property alias struck: label.font.strikeout
        property alias textColor: label.color
        property alias labelName: label.objectName
        property bool accentVisible: false
        property color accentColor: root.violet
        property bool active: false
        property int cardRadius: 16
        width: Math.min(label.implicitWidth, root.noticeWidth - 2 * root.padding) + 2 * root.padding
        height: label.implicitHeight + 2 * 9
        radius: cardRadius
        color: root.glass
        border.color: active ? "#9922d3ee" : root.glassBorder
        border.width: 1

        Rectangle {
            z: -1
            anchors.fill: parent
            anchors.margins: -1
            anchors.topMargin: 0
            anchors.bottomMargin: -2
            radius: bubble.radius + 1
            color: "#4005030f"
        }

        Rectangle {
            visible: bubble.accentVisible
            x: 0
            y: 8
            width: 2
            height: parent.height - 16
            radius: 1
            color: bubble.accentColor
        }

        Text {
            id: label
            x: root.padding
            y: 9
            width: Math.min(implicitWidth, root.noticeWidth - 2 * root.padding)
            color: root.ink
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
    }

    Column {
        id: stack
        x: root.margin
        y: root.margin
        width: root.noticeWidth
        spacing: root.gap

        Repeater {
            model: root.notices

            Bubble {
                objectName: "notice"
                required property string modelData
                anchors.right: parent.right
                labelName: "noticeText"
                text: modelData
            }
        }

        ListView {
            id: stepList
            objectName: "stepList"
            width: root.noticeWidth
            height: Math.min(contentHeight, Math.max(Screen.desktopAvailableHeight - y - 3 * root.margin, 0))
            clip: contentHeight > height
            spacing: 6
            interactive: false
            onCountChanged: positionViewAtEnd()
            onContentHeightChanged: positionViewAtEnd()
            cacheBuffer: 100000
            model: stepModel
            visible: stepModel.count > 0

            delegate: Item {
                id: row
                objectName: "step"
                required property string stepLabel
                required property string stepState
                property string text: stepLabel
                width: stepList.width
                height: bubble.height

                Bubble {
                    id: bubble
                    anchors.right: parent.right
                    labelName: "stepText"
                    cardRadius: 12
                    accentVisible: true
                    accentColor: row.stepState === "playing" ? root.cyan
                               : row.stepState === "failed" ? root.rose
                               : root.violet
                    active: row.stepState === "playing"
                    text: row.stepLabel
                    weight: row.stepState === "playing" ? Font.Medium : Font.Normal
                    struck: row.stepState === "done"
                    textColor: row.stepState === "failed" ? root.failedText : root.ink
                    opacity: root.stepOpacity[row.stepState]
                    Behavior on opacity { NumberAnimation { duration: root.motionMs } }
                }
            }

            add: Transition {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: root.motionMs }
                NumberAnimation { property: "y"; from: stepList.contentHeight + 12; duration: root.motionMs; easing.type: Easing.OutCubic }
            }

            remove: Transition {
                NumberAnimation { property: "opacity"; to: 0; duration: root.motionMs }
                NumberAnimation { property: "y"; to: -12; duration: root.motionMs; easing.type: Easing.InCubic }
            }

            displaced: Transition {
                NumberAnimation { property: "y"; duration: root.motionMs; easing.type: Easing.OutCubic }
            }
        }
    }
}
