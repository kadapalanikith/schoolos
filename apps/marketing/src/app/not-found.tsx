import { Button, EmptyState } from "@schoolos/ui";
import { Compass } from "lucide-react";
import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl px-5 py-24">
      <EmptyState
        icon={<Compass aria-hidden />}
        title="This page isn't here"
        description="The link may be old or mistyped."
        action={
          <Button asChild>
            <Link href="/">Go to the home page</Link>
          </Button>
        }
      />
    </div>
  );
}
