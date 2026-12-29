import QtQuick

// A World and one look at it, for light.py.
Item {
    property alias flat: scene.flat
    World { id: ground }
    Scene { id: scene; objectName: "scene"; anchors.fill: parent; world: ground }
}
