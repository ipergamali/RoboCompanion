import QtQuick 6.5
import QtQuick.Layouts
import QtQuick.Controls 6.5 as Controls
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.plasmoid
import org.kde.plasma.plasma5support as Plasma5Support

PlasmoidItem {
    id: root
    objectName: "robocompanion"
    width: 240
    height: 260
    implicitWidth: 240
    implicitHeight: 260

    property string baseAnimation: "robot_idle.gif"
    property string baseMood: "Curious \uD83E\uDD16"
    property string baseState: "idle"
    property int energyLevel: 95
    property string overrideAnimation: ""
    property string overrideMood: ""
    property bool walking: false
    property bool stageReady: false
    property Item stageItem: null
    property Item robotWrapperItem: null

    readonly property string currentAnimation: asset(overrideAnimation !== "" ? overrideAnimation : baseAnimation)
    readonly property string currentMoodLabel: overrideMood !== "" ? overrideMood : baseMood
    readonly property int displayEnergy: Math.max(0, Math.min(100, energyLevel))

    function asset(name) {
        return Qt.resolvedUrl("../assets/" + name);
    }

    function localScriptPath() {
        const url = Qt.resolvedUrl("../scripts/robot_logic.py");
        const asString = url && url.toString ? url.toString() : String(url);
        return asString.startsWith("file://") ? asString.substring(7) : asString;
    }

    function scriptCommand(extraArgs) {
        const nonce = Date.now();
        const suffix = extraArgs && extraArgs.length ? (" " + extraArgs) : "";
        return "python3 " + localScriptPath() + suffix + " --nonce " + nonce;
    }

    function markInteraction() {
        inactivityTimer.restart();
        notifyScript("--event interaction");
    }

    function setBaseState(animationName, moodText, stateName) {
        if (animationName)
            baseAnimation = animationName;
        if (moodText)
            baseMood = moodText;
        if (stateName)
            baseState = stateName;
    }

    function applyEnergy(value) {
        if (value === undefined || value === null)
            return;
        const numeric = Number(value);
        if (!Number.isNaN(numeric))
            energyLevel = Math.round(Math.max(0, Math.min(100, numeric)));
    }

    function setTemporaryState(animationName, moodText, durationMs) {
        overrideAnimation = animationName || "";
        overrideMood = moodText || "";
        if (overrideAnimation === "" && overrideMood === "") {
            overrideTimer.stop();
        } else {
            overrideTimer.interval = durationMs || 2000;
            overrideTimer.restart();
        }
    }

    function clearOverride() {
        overrideAnimation = "";
        overrideMood = "";
    }

    function centerRobot() {
        if (!stageReady || !stageItem || !robotWrapperItem)
            return;
        robotWrapperItem.x = Math.max(0, (stageItem.width - robotWrapperItem.width) / 2);
    }

    function toggleWalking() {
        markInteraction();
        if (walking) {
            walking = false;
            walkAnimation.stop();
            setBaseState("robot_idle.gif", "Content \uD83D\uDE42", "idle");
            centerRobot();
            notifyScript("--event stop_walk");
        } else {
            walking = true;
            setBaseState("robot_walk_right.gif", "Exploring \uD83E\uDD16", "walk");
            walkAnimation.restart();
            notifyScript("--event start_walk");
        }
    }

    function applyExternalState(state) {
        if (!state)
            return;
        if (state.mood_text)
            baseMood = state.mood_text;
        if (state.animation)
            baseAnimation = state.animation;
        if (state.state)
            baseState = state.state;
        if (state.walking !== undefined) {
            walking = !!state.walking;
            if (walking)
                walkAnimation.restart();
            else
                walkAnimation.stop();
        }
        if (state.position !== undefined && stageReady && stageItem && robotWrapperItem) {
            const clamped = Math.max(0, Math.min(stageItem.width - robotWrapperItem.width, Number(state.position) || 0));
            robotWrapperItem.x = clamped;
        }
        if (state.last_interaction_ms !== undefined) {
            const remaining = Math.max(0, inactivityTimer.interval - state.last_interaction_ms);
            if (remaining > 0)
                inactivityTimer.restart();
        }
        if (state.energy !== undefined)
            applyEnergy(state.energy);
    }

    function refreshExternalState() {
        robotDataSource.connectSource(scriptCommand("--status"));
    }

    function notifyScript(argumentString) {
        robotDataSource.connectSource(scriptCommand(argumentString));
    }

    fullRepresentation: ColumnLayout {
        anchors.fill: parent
        spacing: 8

        Item {
            id: stage
            Layout.fillWidth: true
            Layout.preferredHeight: 190
            clip: false

            Component.onCompleted: {
                root.stageItem = stage;
                root.stageReady = true;
                root.centerRobot();
            }

            Item {
                id: robotWrapper
                width: robotImage.implicitWidth
                height: robotImage.implicitHeight
                y: stage.height - height

                Component.onCompleted: {
                    root.robotWrapperItem = robotWrapper;
                    if (!root.stageReady)
                        root.stageReady = true;
                    root.centerRobot();
                }

                Controls.ToolTip.visible: hoverHandler.active
                Controls.ToolTip.text: "Hi, human!"
                Controls.ToolTip.timeout: 1500

                AnimatedImage {
                    id: robotImage
                    anchors.fill: parent
                    source: currentAnimation
                    playing: true
                    cache: false
                }

                HoverHandler {
                    id: hoverHandler
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.Stylus
                    onActiveChanged: {
                        if (active) {
                            markInteraction();
                            setTemporaryState("robot_wave.gif", "Happy \uD83D\uDE0A", 2200);
                            notifyScript("--event wave");
                        }
                    }
                }

                TapHandler {
                    onTapped: toggleWalking();
                }
            }
        }

        PlasmaComponents.Label {
            id: statusLabel
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: "Mood: " + currentMoodLabel + " | Energy: " + displayEnergy + "%"
        }
    }

    SequentialAnimation {
        id: walkAnimation
        running: root.walking
        loops: Animation.Infinite

        ScriptAction { script: root.setBaseState("robot_walk_right.gif", root.currentMoodLabel, "walk"); }
        NumberAnimation {
            target: root.robotWrapperItem
            property: "x"
            to: root.stageItem && root.robotWrapperItem
                ? Math.max(0, root.stageItem.width - root.robotWrapperItem.width)
                : 0
            duration: 4500
            easing.type: Easing.InOutQuad
        }
        PauseAnimation { duration: 400 }
        ScriptAction { script: root.setBaseState("robot_walk_left.gif", root.currentMoodLabel, "walk"); }
        NumberAnimation {
            target: root.robotWrapperItem
            property: "x"
            to: 0
            duration: 4500
            easing.type: Easing.InOutQuad
        }
        PauseAnimation { duration: 400 }
    }

    Timer {
        id: overrideTimer
        repeat: false
        onTriggered: clearOverride();
    }

    Timer {
        id: inactivityTimer
        interval: 30000
        repeat: false
        onTriggered: {
            walking = false;
            walkAnimation.stop();
            setBaseState("robot_sleep.gif", "Sleepy \uD83D\uDE34", "sleep");
            centerRobot();
            notifyScript("--event sleep");
        }
    }

    Timer {
        id: stateTimer
        interval: 45000
        repeat: true
        running: true
        onTriggered: refreshExternalState();
    }

    Plasma5Support.DataSource {
        id: robotDataSource
        engine: "executable"
        connectedSources: []
        interval: 0
        onNewData: function(sourceName, data) {
            if (!data) {
                robotDataSource.disconnectSource(sourceName);
                return;
            }
            const output = data["stdout"] || "";
            if (output.length > 0) {
                try {
                    const state = JSON.parse(output);
                    applyExternalState(state);
                } catch (err) {
                    console.warn("RoboCompanion: unable to parse state", err, output);
                }
            }
            robotDataSource.disconnectSource(sourceName);
        }
    }

    Component.onCompleted: {
        centerRobot();
        inactivityTimer.start();
        stateTimer.start();
        refreshExternalState();
    }
}
