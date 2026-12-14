"use client";

import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Segmented, StatusBadge, type AttendanceStatus } from "@schoolos/ui";
import { CalendarOff, Check, Clock3, X } from "lucide-react";
import { useState } from "react";

export function SegmentedDemo() {
  const [v, setV] = useState<AttendanceStatus>("present");
  return (
    <div className="flex flex-wrap items-center gap-4">
      <Segmented
        aria-label="Attendance status"
        size="lg"
        value={v}
        onValueChange={setV}
        options={[
          { value: "present", label: "Present", icon: <Check aria-hidden />, activeClassName: "!bg-success-soft !text-success" },
          { value: "absent", label: "Absent", icon: <X aria-hidden />, activeClassName: "!bg-danger-soft !text-danger" },
          { value: "late", label: "Late", icon: <Clock3 aria-hidden />, activeClassName: "!bg-warning-soft !text-warning" },
          { value: "leave", label: "Leave", icon: <CalendarOff aria-hidden />, activeClassName: "!bg-info-soft !text-info" },
        ]}
      />
      <StatusBadge status={v} />
    </div>
  );
}

export function DialogDemo() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="secondary">Open confirmation</Button>
      </DialogTrigger>
      <DialogContent title="Submit attendance for Class 7B?" description="3 absent, 1 late. Parents of absent students will be notified.">
        <div className="flex justify-end gap-2">
          <DialogClose asChild>
            <Button variant="ghost">Keep editing</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button>Submit</Button>
          </DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function LoadingButtonDemo() {
  const [loading, setLoading] = useState(false);
  return (
    <Button
      loading={loading}
      onClick={() => {
        setLoading(true);
        setTimeout(() => setLoading(false), 1500);
      }}
    >
      {loading ? "Saving…" : "Save (try me)"}
    </Button>
  );
}
