(function () {
    "use strict";

    if (window.location.pathname !== "/") {
        return;
    }

    const isStandalone =
        window.matchMedia("(display-mode: standalone)").matches ||
        window.navigator.standalone === true;

    if (isStandalone) {
        window.location.replace(
            "/app" + window.location.search + window.location.hash
        );
    }
})();