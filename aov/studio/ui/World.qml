import QtQuick
import QtQuick3D
import QtQuick3D.AssetUtils

// The clip in 3D: map, bodies and movement, no effects and no real light. It stands outside of every view, or a second view of it would stay empty.
Node {
    objectName: "world"
    DirectionalLight { eulerRotation: Qt.vector3d(-49, -39, 0); color: "#fff1da"; ambientColor: "#8f9488"; brightness: .8 }
    RuntimeLoader { objectName: "loader" }
}
