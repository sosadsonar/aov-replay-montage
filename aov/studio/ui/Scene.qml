import QtQuick
import QtQuick3D
import QtQuick3D.Helpers

// A look at a World. Python (light.Theatre) sets the time, the light and the camera.
View3D {
    id: view
    required property World world
    property alias eye: eye
    property color sky: "#93a4b4"
    property real near: 60
    property real far: 210
    property bool flat: false                              // the map from straight above
    camera: flat ? above : eye
    importScene: world
    property real sharp: 0                                 // metres away that are in focus; 0: everything is
    property real soft: 0                                  // share of the picture that something far away is smeared over then
    environment: sharp > 0 && !flat ? deep : plain
    ExtendedSceneEnvironment { id: deep
        clearColor: view.sky; backgroundMode: SceneEnvironment.Color; antialiasingMode: SceneEnvironment.MSAA; antialiasingQuality: SceneEnvironment.High
        fog: Fog { enabled: true; color: view.sky; depthEnabled: true; depthNear: view.near; depthFar: view.far; density: .9 }
        depthOfFieldEnabled: true; depthOfFieldFocusDistance: view.sharp; depthOfFieldFocusRange: Math.min(3, view.sharp * .3); depthOfFieldBlurAmount: Math.min(12, view.soft * view.width / 6)
    }
    SceneEnvironment { id: plain
        clearColor: view.flat ? "#0c1220" : view.sky; backgroundMode: SceneEnvironment.Color
        antialiasingMode: SceneEnvironment.MSAA; antialiasingQuality: SceneEnvironment.High
        fog: Fog { enabled: !view.flat; color: view.sky; depthEnabled: true; depthNear: view.near; depthFar: view.far; density: .9 }
    }
    PerspectiveCamera { id: eye; objectName: "eye"; clipNear: .1; clipFar: 400; fieldOfViewOrientation: PerspectiveCamera.Horizontal }
    OrthographicCamera { id: above; y: 150; eulerRotation.x: -90; clipNear: .1; clipFar: 400; horizontalMagnification: Math.max(view.width, 1) / 128; verticalMagnification: Math.max(view.height, 1) / 128 }
}
