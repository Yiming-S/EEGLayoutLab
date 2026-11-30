"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { useLanguage } from "@/components/language-provider";
import type { ElectrodeDesign } from "@/lib/design-decision";
import type { SpacingMm } from "@/lib/spacing";
import { saveStudyHandoff } from "./robustness-draft";

/** The coordinates go to a new study with the page's minimum spacing (plan 0005 slice 9); none while it is invalid. */
export function CoordinateStudyLink({ design, spacing = 4 }: { design: ElectrodeDesign; spacing?: SpacingMm | null }) {
  const { tx } = useLanguage(),
    [error, setError] = useState("");
  return (
    <div className="space-y-2">
      <Button
        type="button"
        variant="outline"
        disabled={spacing === null}
        onClick={() => {
          if (spacing === null) return;
          try {
            saveStudyHandoff(window.sessionStorage, design, spacing);
            window.location.assign("/robustness?draft=1");
          } catch (caught) {
            setError(caught instanceof Error ? caught.message : "研究坐标草稿无法保存");
          }
        }}
      >
        {tx("用此坐标创建稳健性研究")}
      </Button>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {tx(error)}
        </p>
      )}
    </div>
  );
}
