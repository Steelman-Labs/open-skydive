import QtQuick
import QtQuick.Shapes

Window {
    id: root

    property bool running: false
    property string voice: "off"
    property string work: "none"
    property string task: ""
    property bool showSpeech: true
    property string modelText: ""
    property string questionText: ""
    property var choices: []
    property bool shown: false
    property bool typing: false
    property bool menuOpen: false
    property int settleLifetimeMs: 5000
    property int tooltipDelayMs: 600
    property bool tooltipReady: false

    readonly property var voiceNames: ({
        "off": "Idle",
        "listening": "Listening",
        "hearing": "Hearing you",
        "transcribing": "Transcribing"
    })
    readonly property var workNames: ({
        "thinking": "Thinking",
        "acting": "Dexter is acting",
        "asking": "Waiting for you",
        "stopping": "Stopping",
        "done": "Done",
        "error": "Failed"
    })
    readonly property string stateName: work === "none" ? voiceNames[voice] : voice === "off" ? workNames[work] : workNames[work] + ", " + voiceNames[voice].toLowerCase()
    readonly property bool working: work === "thinking" || work === "acting"
    readonly property bool speaking: voice === "hearing" || voice === "transcribing"
    readonly property bool busy: work === "thinking" || work === "acting" || work === "asking" || work === "stopping"
    readonly property bool confirmQuestion: questionText.indexOf("?") >= 0 && choices.length === 2 && choices[0] === "Yes" && choices[1] === "No"

    readonly property int panelWidth: 600
    readonly property int orbSize: 72
    readonly property int orbRowHeight: 156
    readonly property int controlHeight: 34
    readonly property int pillPadding: 18
    readonly property int sideMargin: 20
    readonly property int lineWidth: panelWidth - 2 * sideMargin
    readonly property int textPadding: 8
    readonly property int gap: 8
    readonly property int bottomMargin: 12
    readonly property int menuLifetimeMs: 5000
    readonly property color text: "#f4f1ff"
    readonly property color textDim: "#c9c3e6"
    readonly property color muted: "#8f88b5"
    readonly property color hairline: "#3d9a86ff"
    readonly property color accent: "#7c5cff"
    readonly property color accentCyan: "#22d3ee"
    readonly property color danger: "#fb7185"
    readonly property color glass: "#d1161130"
    readonly property color glassRaised: "#cc2a1e5e"
    readonly property color orbIdle: "#0a84ff"
    readonly property color orbListening: "#241a52"
    readonly property color orbHearing: "#ff9f0a"
    readonly property color orbTranscribing: "#8e5e15"
    readonly property color orbWorking: "#241a52"
    readonly property color orbError: "#4c1026"
    readonly property int baseFlags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput

    signal submitted(string text)
    signal choicePicked(int index)
    signal toggleRequested()
    signal stopRequested()
    signal quitRequested()

    function beginTyping() {
        menuOpen = false
        typing = true
        requestActivate()
        field.forceActiveFocus()
    }

    function endTyping() {
        typing = false
        field.text = ""
        field.focus = false
    }

    function toggleTyping() {
        if (typing)
            endTyping()
        else
            beginTyping()
    }

    function submit(text) {
        questionText = ""
        choices = []
        submitted(text)
    }

    function pickChoice(index) {
        questionText = ""
        choices = []
        choicePicked(index)
    }

    function choicesWidth() {
        var total = 0
        for (var i = 0; i < choices.length; i++)
            total += Math.min(Math.ceil(metrics.advanceWidth(choices[i])), lineWidth - 2 * pillPadding) + 2 * pillPadding
        return total + Math.max(choices.length - 1, 0) * gap
    }

    onWorkChanged: {
        if (work === "done" || work === "error")
            settleTimer.restart()
        else
            settleTimer.stop()
    }

    onMenuOpenChanged: {
        if (menuOpen)
            menuTimer.restart()
    }

    visible: shown
    flags: typing ? baseFlags : baseFlags | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    width: panelWidth
    height: orbRow.height + below.height + bottomMargin

    FontMetrics {
        id: metrics
        font.pixelSize: 13
        font.weight: Font.Medium
    }

    Timer {
        id: settleTimer
        interval: root.settleLifetimeMs
        onTriggered: {
            root.work = "none"
            root.task = ""
        }
    }

    Timer {
        id: tooltipTimer
        interval: root.tooltipDelayMs
        onTriggered: root.tooltipReady = true
    }

    Timer {
        id: menuTimer
        interval: root.menuLifetimeMs
        onTriggered: root.menuOpen = false
    }

    // Soft violet/cyan gradient capsule used by pills, choices, buttons and inputs.
    component Surface: Rectangle {
        id: surface
        radius: Math.min(height / 2, 15)
        color: root.glass
        border.color: root.hairline
        border.width: 1

        Rectangle {
            z: -1
            anchors.fill: parent
            anchors.margins: -1
            anchors.topMargin: 0
            anchors.bottomMargin: -2
            radius: surface.radius + 1
            color: "#4005030f"
        }
    }

    component GradientLine: Rectangle {
        id: line
        property color from: root.accent
        property color to: root.accentCyan
        height: 1
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: line.from }
            GradientStop { position: 1.0; color: line.to }
        }
    }

    Item {
        id: orbRow
        width: root.width
        height: root.orbRowHeight

        HoverHandler {
            id: rowHover
        }

        readonly property real hoverX: rowHover.point.position.x
        readonly property bool nearKeyboard: rowHover.hovered
            && hoverX >= keyboard.x - keyboard.anchors.rightMargin
            && hoverX <= orb.x + orb.width + keyboard.anchors.rightMargin

        Item {
            id: orb
            objectName: "orb"
            width: root.orbSize
            height: root.orbSize
            x: (parent.width - width) / 2
            y: 22

            Rectangle {
                id: disc
                objectName: "orbDisc"
                anchors.fill: parent
                radius: width / 2
                color: root.voice === "hearing" ? root.orbHearing
                     : root.voice === "transcribing" ? root.orbTranscribing
                     : root.voice === "listening" ? root.orbListening
                     : root.voice === "off" && root.work === "none" ? root.orbIdle
                     : root.work === "error" ? root.orbError
                     : root.orbWorking
                border.color: root.voice === "listening" ? "#d922d3ee" : root.speaking ? "transparent" : "#559a86ff"
                border.width: root.voice === "listening" ? 2 : 1

                Rectangle {
                    z: -1
                    anchors.fill: parent
                    anchors.margins: -1
                    anchors.topMargin: 0
                    anchors.bottomMargin: -2
                    radius: width / 2
                    color: "#4005030f"
                }

                // Inner highlight for a soft gradient sphere
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 2
                    radius: width / 2
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#40ffffff" }
                        GradientStop { position: 0.55; color: "#00ffffff" }
                        GradientStop { position: 1.0; color: "#26000000" }
                    }
                    visible: !root.speaking
                }

                Text {
                    anchors.centerIn: parent
                    text: root.work === "error" ? "!" : "?"
                    color: root.text
                    font.pixelSize: 26
                    font.weight: Font.DemiBold
                    visible: root.work === "error" || root.work === "asking"
                }

                Rectangle {
                    anchors.centerIn: parent
                    width: 18
                    height: 18
                    radius: 3
                    color: root.text
                    visible: root.work === "stopping"
                }

                Shape {
                    id: check
                    anchors.centerIn: parent
                    width: 30
                    height: 22
                    visible: root.work === "done"
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeColor: root.text
                        strokeWidth: 3.4
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin
                        fillColor: "transparent"
                        startX: 2
                        startY: 11.5
                        PathLine { x: 11; y: 20 }
                        PathLine { x: 28; y: 2 }
                    }
                }

                // Waveform bars while hearing or transcribing
                Row {
                    id: wave
                    anchors.centerIn: parent
                    spacing: 4
                    visible: root.speaking

                    Repeater {
                        model: 5

                        Rectangle {
                            id: bar
                            required property int index
                            width: 4
                            height: 12
                            radius: 2
                            color: "#fff7ed"
                            anchors.verticalCenter: parent.verticalCenter
                            scale: 1

                            SequentialAnimation on scale {
                                running: wave.visible
                                loops: Animation.Infinite
                                PauseAnimation { duration: bar.index * 90 }
                                NumberAnimation { property: "scale"; to: 1.6; duration: 360; easing.type: Easing.InOutSine }
                                NumberAnimation { property: "scale"; to: 0.6; duration: 360; easing.type: Easing.InOutSine }
                            }
                        }
                    }
                }
            }

            // Rotating gradient ring while listening or hearing
            Rectangle {
                id: ring
                anchors.centerIn: parent
                width: root.orbSize + 22
                height: width
                radius: width / 2
                color: "transparent"
                border.width: 2
                border.color: root.speaking ? "#ffe4c4" : root.accentCyan
                opacity: root.voice === "listening" || root.speaking ? 0.9 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: 180 } }

                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: root.speaking ? "#f97316" : root.accent
                        strokeWidth: 2
                        fillColor: "transparent"
                        PathAngleArc {
                            centerX: ring.width / 2
                            centerY: ring.height / 2
                            radiusX: ring.width / 2 - 1
                            radiusY: ring.height / 2 - 1
                            startAngle: 20
                            sweepAngle: 110
                        }
                    }
                    RotationAnimation on rotation {
                        running: ring.visible
                        loops: Animation.Infinite
                        from: 0
                        to: 360
                        duration: root.speaking ? 1200 : 3200
                    }
                }
            }

            Shape {
                id: spinner
                objectName: "spinner"
                anchors.centerIn: parent
                width: root.orbSize - 26
                height: width
                visible: root.working
                preferredRendererType: Shape.CurveRenderer

                ShapePath {
                    strokeColor: "#c9c3e6"
                    strokeWidth: 3
                    capStyle: ShapePath.RoundCap
                    fillColor: "transparent"

                    PathAngleArc {
                        centerX: spinner.width / 2
                        centerY: spinner.height / 2
                        radiusX: spinner.width / 2 - 1.5
                        radiusY: spinner.height / 2 - 1.5
                        startAngle: 0
                        sweepAngle: 270
                    }
                }

                RotationAnimation on rotation {
                    running: spinner.visible
                    loops: Animation.Infinite
                    from: 0
                    to: 360
                    duration: 1000
                }
            }

            MouseArea {
                id: orbArea
                objectName: "orbArea"
                property point pressPoint
                property point windowAtPress
                property bool dragging: false
                anchors.fill: parent
                anchors.margins: -6
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                hoverEnabled: true
                cursorShape: dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                onContainsMouseChanged: {
                    root.tooltipReady = false
                    if (containsMouse)
                        tooltipTimer.restart()
                    else
                        tooltipTimer.stop()
                }
                onPressed: function (mouse) {
                    tooltipTimer.stop()
                    root.tooltipReady = false
                    pressPoint = mapToGlobal(mouse.x, mouse.y)
                    windowAtPress = Qt.point(root.x, root.y)
                    dragging = false
                }
                onPositionChanged: function (mouse) {
                    if (!(mouse.buttons & Qt.LeftButton))
                        return
                    var now = mapToGlobal(mouse.x, mouse.y)
                    if (!dragging && Math.hypot(now.x - pressPoint.x, now.y - pressPoint.y) <= Qt.styleHints.startDragDistance)
                        return
                    dragging = true
                    root.x = windowAtPress.x + now.x - pressPoint.x
                    root.y = windowAtPress.y + now.y - pressPoint.y
                }
                onClicked: function (mouse) {
                    if (mouse.button === Qt.RightButton)
                        root.menuOpen = !root.menuOpen
                    else if (!dragging)
                        root.toggleRequested()
                }
            }
        }

        Surface {
            id: keyboard
            objectName: "keyboardButton"
            width: root.controlHeight
            height: root.controlHeight
            radius: height / 2
            anchors.right: orb.left
            anchors.rightMargin: 20
            anchors.verticalCenter: orb.verticalCenter
            color: root.typing ? root.glassRaised : root.glass
            opacity: orbRow.nearKeyboard || root.typing ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 150 } }

            Rectangle {
                anchors.centerIn: parent
                width: 16
                height: 11
                radius: 2.5
                color: "transparent"
                border.color: "#d9d2ff"
                border.width: 1.2

                Grid {
                    x: 3
                    y: 2.5
                    columns: 4
                    spacing: 1.2

                    Repeater {
                        model: 8

                        Rectangle {
                            width: 1.6
                            height: 1.6
                            color: "#d9d2ff"
                        }
                    }
                }

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: parent.height - 3.6
                    width: 7
                    height: 1.4
                    color: "#d9d2ff"
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.toggleTyping()
            }
        }

        Surface {
            id: stop
            objectName: "stopButton"
            width: stopRow.implicitWidth + 2 * 14
            height: root.controlHeight
            anchors.left: orb.right
            anchors.leftMargin: 20
            anchors.verticalCenter: orb.verticalCenter
            visible: root.running || root.questionText !== ""
            color: stopArea.pressed ? root.glassRaised : root.glass
            border.color: stopArea.containsMouse ? "#88fb7185" : root.hairline

            Row {
                id: stopRow
                anchors.centerIn: parent
                spacing: 7

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 8
                    height: 8
                    radius: 1.5
                    color: root.text
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Stop"
                    color: "#e9e4ff"
                    font.pixelSize: 13
                    font.weight: Font.Medium
                }
            }

            MouseArea {
                id: stopArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.stopRequested()
            }
        }

        Text {
            id: stateLabel
            objectName: "stateLabel"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: orb.bottom
            anchors.topMargin: 12
            text: root.stateName
            color: "#e9e4ff"
            font.pixelSize: 15
            font.weight: Font.DemiBold
            font.letterSpacing: 0.4
        }
    }

    Column {
        id: below
        anchors.top: orbRow.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        width: root.lineWidth
        spacing: root.gap

        Surface {
            id: statusPill
            objectName: "statusPill"
            anchors.horizontalCenter: parent.horizontalCenter
            width: pillText.width + 2 * root.pillPadding
            height: Math.max(root.controlHeight, pillText.height + 2 * root.textPadding)
            visible: root.showSpeech && root.task !== ""

            Row {
                anchors.centerIn: parent
                spacing: 9

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 6
                    height: 6
                    radius: 3
                    color: root.accentCyan
                }

                Text {
                    id: pillText
                    objectName: "pillText"
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, root.lineWidth - 2 * root.pillPadding - 15)
                    text: root.task
                    color: root.textDim
                    font.pixelSize: 13
                    wrapMode: Text.Wrap
                }
            }
        }

        Surface {
            id: questionPill
            objectName: "questionPill"
            anchors.horizontalCenter: parent.horizontalCenter
            width: question.width + 2 * root.pillPadding
            height: Math.max(root.controlHeight + 2, question.height + 2 * root.textPadding)
            radius: 18
            visible: root.questionText !== ""
            border.color: "#999a86ff"

            GradientLine {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 1
                anchors.leftMargin: parent.radius
                anchors.rightMargin: parent.radius
                opacity: 0.7
            }

            Text {
                id: question
                objectName: "questionText"
                anchors.centerIn: parent
                width: Math.min(implicitWidth, root.lineWidth - 2 * root.pillPadding)
                text: root.questionText
                color: root.text
                font.pixelSize: 14
                font.weight: Font.Medium
                wrapMode: Text.Wrap
            }
        }

        Flow {
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(root.choicesWidth(), root.lineWidth)
            spacing: root.gap
            visible: root.questionText !== "" && root.choices.length > 0

            Repeater {
                model: root.choices

                Surface {
                    objectName: "choiceButton"
                    required property string modelData
                    required property int index
                    property alias text: label.text
                    width: label.width + 2 * root.pillPadding
                    height: Math.max(root.controlHeight, label.height + 2 * root.textPadding)
                    color: root.confirmQuestion && index === 0
                        ? (choiceArea.pressed ? "#996a50f0" : "#c06a50f0")
                        : (choiceArea.pressed ? root.glassRaised : "#2e7c5cff")
                    border.color: root.confirmQuestion && index === 0 ? "transparent" : "#889a86ff"
                    border.width: 1

                    Text {
                        id: label
                        anchors.centerIn: parent
                        width: Math.min(implicitWidth, root.lineWidth - 2 * root.pillPadding)
                        text: modelData
                        color: root.confirmQuestion && index === 0 ? "#ffffff" : "#efeaff"
                        font.pixelSize: 13
                        font.weight: Font.Medium
                        wrapMode: Text.Wrap
                    }

                    MouseArea {
                        id: choiceArea
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.pickChoice(index)
                    }
                }
            }
        }

        Surface {
            id: typingBar
            anchors.horizontalCenter: parent.horizontalCenter
            width: 380
            height: 40
            visible: root.typing
            radius: height / 2
            border.color: field.activeFocus ? "#9a86ff" : root.hairline

            Text {
                anchors.verticalCenter: parent.verticalCenter
                x: 18
                text: root.questionText !== "" ? "Type an answer" : root.running ? "Type a steer" : "Type a task"
                color: root.muted
                font.pixelSize: 14
                visible: field.text === ""
            }

            TextInput {
                id: field
                objectName: "textField"
                anchors.verticalCenter: parent.verticalCenter
                x: 18
                width: parent.width - 36
                color: root.text
                selectionColor: "#7c5cff"
                font.pixelSize: 14
                clip: true
                Keys.onEscapePressed: root.endTyping()
                onAccepted: {
                    var text = field.text.trim()
                    if (text === "")
                        return
                    root.endTyping()
                    root.submit(text)
                }
            }
        }

        Surface {
            objectName: "quitButton"
            anchors.horizontalCenter: parent.horizontalCenter
            width: quitLabel.implicitWidth + 2 * root.pillPadding
            height: root.controlHeight - 4
            visible: root.menuOpen
            color: quitArea.pressed ? root.glassRaised : root.glass

            Text {
                id: quitLabel
                anchors.centerIn: parent
                text: "Quit Open Skydive"
                color: "#e9e4ff"
                font.pixelSize: 12
            }

            MouseArea {
                id: quitArea
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    root.menuOpen = false
                    root.quitRequested()
                }
            }
        }
    }

    Rectangle {
        id: tooltip
        objectName: "orbTooltip"
        z: 10
        x: (stop.visible ? stop.x + stop.width : orb.x + orb.width) + 10
        y: orb.y + (orb.height - height) / 2
        width: tooltipText.implicitWidth + 16
        height: tooltipText.implicitHeight + 8
        radius: 6
        color: "#e6141028"
        border.color: root.hairline
        border.width: 1
        visible: root.tooltipReady && orbArea.containsMouse && !orbArea.pressed

        Text {
            id: tooltipText
            objectName: "orbTooltipText"
            anchors.centerIn: parent
            text: root.stateName
            color: root.text
            font.pixelSize: 12
        }
    }
}
