const { createElement: h, useState, useEffect } = SP_REACT;
const loader = window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit;
const api = loader.connect(2, "Screen Off");

function Content() {
  const [status, setStatus] = useState({
    screen_off: false,
    brightness: 0,
    max_brightness: 4095,
    wake_on_touch: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function refresh() {
    try {
      const next = await api.call("get_status");
      if (next) setStatus(next);
    } catch (e) {
      console.error("Screen Off get_status", e);
    }
  }

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 1000);
    let removeListener = null;
    if (typeof api.addEventListener === "function") {
      try {
        removeListener = api.addEventListener("screen_off_state", (next) => {
          if (next) setStatus(next);
        });
      } catch (e) {
        console.warn("Screen Off addEventListener", e);
      }
    }
    return () => {
      clearInterval(timer);
      if (typeof removeListener === "function") {
        removeListener();
      } else if (typeof api.removeEventListener === "function") {
        try {
          api.removeEventListener("screen_off_state");
        } catch {}
      }
    };
  }, []);

  async function toggleScreenOff(checked) {
    setBusy(true);
    setError("");
    try {
      const next = await api.call("set_screen_off", !!checked);
      if (next) setStatus(next);
    } catch (e) {
      console.error("Screen Off set_screen_off", e);
      setError("切換螢幕狀態失敗");
    } finally {
      setBusy(false);
    }
  }

  async function toggleWakeOnTouch(checked) {
    setBusy(true);
    setError("");
    try {
      const next = await api.call("set_wake_on_touch", !!checked);
      if (next) setStatus(next);
    } catch (e) {
      console.error("Screen Off set_wake_on_touch", e);
      setError("更新設定失敗");
    } finally {
      setBusy(false);
    }
  }

  const PanelSection = DFL.PanelSection || (({ title, children }) => h("div", null, title, children));
  const PanelSectionRow = DFL.PanelSectionRow || (({ children }) => h("div", null, children));
  const ToggleField = DFL.ToggleField;

  return h(
    PanelSection,
    { title: "螢幕控制" },
    h(
      PanelSectionRow,
      null,
      h(ToggleField, {
        label: "關閉螢幕",
        description: "關閉螢幕背光，動搖桿或按鍵自動點亮",
        checked: !!status.screen_off,
        disabled: busy,
        onChange: toggleScreenOff,
      })
    ),
    h(
      PanelSectionRow,
      null,
      h(ToggleField, {
        label: "觸控也可喚醒",
        description: "開啟後，點擊觸控螢幕也會點亮螢幕",
        checked: !!status.wake_on_touch,
        disabled: busy,
        onChange: toggleWakeOnTouch,
      })
    ),
    h(
      PanelSectionRow,
      null,
      h(
        "div",
        {
          style: {
            fontSize: 12,
            color: status.screen_off ? "#ffd166" : "#a6dcff",
            padding: "4px 0",
          },
        },
        status.screen_off
          ? "螢幕已關閉（移動搖桿或按下按鍵即自動點亮）"
          : `螢幕開啟中（目前亮度：${status.brightness} / ${status.max_brightness}）`
      )
    ),
    error
      ? h(
          PanelSectionRow,
          null,
          h("div", { style: { fontSize: 12, color: "#ff7b7b" } }, error)
        )
      : null
  );
}

export default function plugin() {
  return {
    name: "Screen Off",
    icon: h(
      "svg",
      {
        viewBox: "0 0 24 24",
        width: "1em",
        height: "1em",
        fill: "none",
        stroke: "currentColor",
        strokeWidth: 2,
        strokeLinecap: "round",
        strokeLinejoin: "round",
      },
      h("rect", { x: 2, y: 4, width: 20, height: 14, rx: 2 }),
      h("path", { d: "M8 21h8M12 18v3M4 2l16 16" })
    ),
    content: h(Content),
    onDismount() {},
  };
}
