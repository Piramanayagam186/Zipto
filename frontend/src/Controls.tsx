import * as Menu from "@radix-ui/react-select";
import { Check, ChevronDown, ChevronUp } from "lucide-react";
import type { CSSProperties } from "react";
import logo from "../../assets/night-owl-logo.png";

export function Owl() {
  return (
    <span className="owl" aria-hidden="true">
      <img src={logo} alt="" />
    </span>
  );
}

// Use the same transparent source as the wordmark, with a tighter square viewport for tabs.
export function installFavicon() {
  const source = new Image();
  source.onload = () => {
    for (const size of [16, 32]) {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext("2d")!;
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(source, 365, 244, 626, 626, 0, 0, size, size);
      const link = document.createElement("link");
      link.rel = "icon";
      link.type = "image/png";
      link.sizes.add(size + "x" + size);
      link.href = canvas.toDataURL();
      document.head.append(link);
    }
  };
  source.src = logo;
}

type Option<T extends string> =
  T | { value: T; label: string; disabled?: boolean };
export function Select<T extends string>({
  label,
  options,
  value,
  onChange,
  active = false,
}: {
  label: string;
  options: Option<T>[];
  value: T;
  onChange: (v: T) => void;
  active?: boolean;
}) {
  return (
    <Menu.Root value={value} onValueChange={(v) => onChange(v as T)}>
      <Menu.Trigger
        aria-label={label}
        className={"choice" + (active ? " active" : "")}
      >
        <Menu.Value />
        <Menu.Icon asChild>
          <ChevronDown size={16} />
        </Menu.Icon>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          className="menu"
          position="popper"
          sideOffset={5}
          align="start"
          collisionPadding={10}
          aria-label={label}
        >
          <Menu.ScrollUpButton className="menu-scroll">
            <ChevronUp size={16} />
          </Menu.ScrollUpButton>
          <Menu.Viewport>
            {options.map((item) => {
              const option =
                typeof item === "string"
                  ? { value: item, label: item, disabled: false }
                  : item;
              return (
                <Menu.Item
                  className="option"
                  key={option.value}
                  value={option.value}
                  disabled={option.disabled}
                >
                  <Menu.ItemText>{option.label}</Menu.ItemText>
                  <Menu.ItemIndicator>
                    <Check size={16} />
                  </Menu.ItemIndicator>
                </Menu.Item>
              );
            })}
          </Menu.Viewport>
          <Menu.ScrollDownButton className="menu-scroll">
            <ChevronDown size={16} />
          </Menu.ScrollDownButton>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

export function VolumeSlider({
  value,
  max,
  onChange,
}: {
  value: number;
  max: number;
  onChange: (v: string) => void;
}) {
  const min = 0;
  const level = Math.max(min, Math.min(max, value));
  const progress = (level - min) / (max - min);
  const display = Number(level.toFixed(2));
  return (
    <div
      className="volume"
      style={
        {
          "--progress": progress,
          "--inset": Math.max(10, String(display).length * 4) + "px",
        } as CSSProperties
      }
    >
      <div className="track">
        <span />
      </div>
      <input
        type="range"
        aria-label="Volume slider"
        min={min}
        max={max}
        step="any"
        value={level}
        onChange={(e) => onChange(String(Math.round(e.target.valueAsNumber)))}
        onKeyDown={(e) => {
          const targets: Record<string, number> = {
            ArrowUp: Math.floor(level) + 1,
            ArrowRight: Math.floor(level) + 1,
            ArrowLeft: Math.ceil(level) - 1,
            ArrowDown: Math.ceil(level) - 1,
            Home: min,
            End: max,
            PageUp: Math.round(level) + 10,
            PageDown: Math.round(level) - 10,
          };
          if (Object.hasOwn(targets, e.key)) {
            e.preventDefault();
            onChange(String(Math.min(max, Math.max(min, targets[e.key]))));
          }
        }}
      />
      <div className="thumb-label" aria-hidden="true">
        <span key={display}>{display}</span>
      </div>
      <small>
        <span>{min}</span>
        <span>Orders per store-night</span>
        <span>{max}</span>
      </small>
    </div>
  );
}
