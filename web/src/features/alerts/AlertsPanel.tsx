"use client";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Switch } from "@/components/ui/switch";
import type { Support } from "@/lib/push";
import { useAction } from "@/lib/useAction";

export type AlertValues = {
  new_job: boolean;
  brief: boolean;
  quiet: boolean;
  quiet_start: string;
  quiet_end: string;
  max_per_day: number;
};

export type Alerts = AlertValues & { version: number; devices: number; set_up: boolean };

export type Device = {
  support: Support;
  /** Alerts are on in this browser. */
  on: boolean;
  turnOn: () => Promise<void>;
  turnOff: () => Promise<void>;
};

/** "22:00" as "10 PM". */
export function clockWords(value: string): string {
  const [hour = 0, minute = 0] = value.split(":").map(Number);
  const twelve = hour % 12 === 0 ? 12 : hour % 12;
  const minutes = minute === 0 ? "" : `:${String(minute).padStart(2, "0")}`;
  return `${twelve}${minutes} ${hour < 12 ? "AM" : "PM"}`;
}

const CAPS = [1, 2, 3, 5, 8, 10, 15, 20];

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-11 flex-wrap items-center justify-between gap-3 border-t border-rule py-2.5">
      <span className="text-sm">{label}</span>
      {children}
    </div>
  );
}

function DeviceBlock({ alerts, device }: { alerts: Alerts; device: Device }) {
  const on = useAction(device.turnOn);
  const off = useAction(device.turnOff);
  let words = "";
  if (!alerts.set_up) {
    words = "Phone alerts are not set up on the server yet (see the README).";
  } else if (device.support === "needs-install") {
    words = "On iPhone, add NxtRole to your home screen first, then turn alerts on there.";
  } else if (device.support === "unsupported") {
    words = "This browser cannot receive alerts.";
  }
  return (
    <div className="flex flex-col items-start gap-2 border-t border-rule pt-3">
      <p role="status" className="text-sm font-semibold">
        {device.on ? "✓ Alerts are on for this device." : "Alerts are off on this device."}
      </p>
      {words ? (
        <p className="text-sm text-ink-2">{words}</p>
      ) : device.on ? (
        <Button loading={off.busy} onClick={() => void off.run()}>
          Turn off alerts here
        </Button>
      ) : (
        <Button variant="ink" loading={on.busy} onClick={() => void on.run()}>
          Turn on alerts
        </Button>
      )}
      <FormProblem>{on.problem ?? off.problem}</FormProblem>
    </div>
  );
}

/** The alert choices of Sources and memory and setup step 5 (FR-089, FR-091). */
export function AlertsPanel({
  alerts,
  onChange,
  device,
}: {
  alerts: Alerts;
  onChange: (values: Partial<AlertValues>) => Promise<void>;
  device: Device;
}) {
  const save = useAction(onChange);
  const set = (values: Partial<AlertValues>) => void save.run(values);
  const quiet = `Quiet hours, ${clockWords(alerts.quiet_start)} to ${clockWords(alerts.quiet_end)}`;

  return (
    <section aria-labelledby="alerts-title" className="flex flex-col">
      <h2 id="alerts-title" className="heading pb-1.5 text-[22px]">
        Alerts
      </h2>
      <Row label="Phone alert: new job, score 80+, High trust">
        <Switch
          aria-label="Phone alert: new job, score 80+, High trust"
          checked={alerts.new_job}
          disabled={save.busy}
          onCheckedChange={(value) => set({ new_job: value })}
        />
      </Row>
      <Row label="Morning brief at 7:00 AM IST">
        <Switch
          aria-label="Morning brief at 7:00 AM IST"
          checked={alerts.brief}
          disabled={save.busy}
          onCheckedChange={(value) => set({ brief: value })}
        />
      </Row>
      <Row label={quiet}>
        <Switch
          aria-label="Quiet hours"
          checked={alerts.quiet}
          disabled={save.busy}
          onCheckedChange={(value) => set({ quiet: value })}
        />
      </Row>
      {alerts.quiet && (
        <div className="flex flex-wrap gap-4 pb-2.5 text-sm">
          {(["quiet_start", "quiet_end"] as const).map((name) => (
            <label key={name} className="flex items-center gap-2">
              {name === "quiet_start" ? "From" : "To"}
              <input
                type="time"
                defaultValue={alerts[name]}
                key={alerts[name]}
                disabled={save.busy}
                onBlur={(event) => {
                  const value = event.target.value;
                  if (value && value !== alerts[name]) set({ [name]: value });
                }}
                className="h-11 rounded-[var(--radius-input)] border border-rule-2 bg-card px-2"
              />
            </label>
          ))}
        </div>
      )}
      <Row label="Most job alerts a day">
        <Select
          aria-label="Most job alerts a day"
          value={alerts.max_per_day}
          disabled={save.busy}
          onChange={(event) => set({ max_per_day: Number(event.target.value) })}
        >
          {[...new Set([...CAPS, alerts.max_per_day])]
            .sort((a, b) => a - b)
            .map((count) => (
              <option key={count} value={count}>
                {count}
              </option>
            ))}
        </Select>
      </Row>
      <FormProblem>{save.problem}</FormProblem>
      <DeviceBlock alerts={alerts} device={device} />
      <p className="pt-2 text-[13px] text-ink-3">
        Alerts go to this app on your phone. Install NxtRole from the browser menu to get them.
      </p>
    </section>
  );
}
