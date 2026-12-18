export function ClinicalDisclaimerBanner() {
  return (
    <div
      role="note"
      aria-label="Clinical validity disclaimer"
      className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
    >
      <span className="font-semibold">Research & Technical Assessment Notice:</span>{" "}
      Automated checks in MedDataHub evaluate statistical and technical data properties only.
      They do <strong>not</strong> establish clinical validity, diagnostic accuracy, or regulatory
      suitability without domain-expert review.
    </div>
  );
}
