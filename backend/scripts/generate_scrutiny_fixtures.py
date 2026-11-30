"""Create clearly fictional PDFs for local scrutiny demonstrations and acceptance tests."""
from pathlib import Path

import fitz


OUT = Path(__file__).resolve().parents[1] / "sample_data" / "scrutiny_acceptance"
NOTICE = (
    "FICTIONAL ACCEPTANCE FIXTURE — NOT AN ACTUAL MINING SUBMISSION. "
    "Any named demo requirement is a synthetic test condition, not Indian law, "
    "an IBM guideline, an approval, or an official publication."
)


DOCUMENTS = {
    "Plan_A_Cedar_Ridge.pdf": [
        ("Plan A — Cedar Ridge Limestone Project", [
            NOTICE,
            "Candidate: A — technically coherent demonstration case",
            "Project: Cedar Ridge limestone mine; location: fictional district, Rajasthan.",
            "Submission type: illustrative mining plan. Status: synthetic educational data.",
            "Design basis: open-cast, mechanized limestone extraction with phased benches.",
            "Proposed production: 0.50 million tonnes per year throughout the document.",
            "Conceptual recoverable resource: 17.1 million tonnes; conceptual lease area: 42 ha.",
            "These quantities are invented for software testing and are not geological estimates.",
        ]),
        ("Operations, water and safeguards", [
            "Bench height: 6 m; bench width: 12 m; slope monitoring is planned at active faces.",
            "Equipment: two excavators, six haul trucks, one drill rig and one mobile crusher.",
            "Drilling and blasting are described as controlled operations with exclusion zones.",
            "Illustrative annual water demand: 85 KLD. Illustrative available source estimate: 105 KLD.",
            "Dust suppression, runoff settling, noise controls and worker PPE are described.",
            "The plan includes a geotechnical monitoring schedule and emergency response section.",
            "Synthetic test condition DEMO-MANDATORY-01: emergency response section is present.",
        ]),
        ("Phasing and closure interface", [
            "Progressive reclamation is planned for exhausted sectors while mining continues elsewhere.",
            "Topsoil is stored separately; native species planting and post-closure monitoring are proposed.",
            "The closure interface identifies stabilization, water-quality monitoring and public safety.",
            "Financial estimates and all other values in this fixture are fictional and illustrative.",
        ]),
    ],
    "Plan_B_Silver_Creek.pdf": [
        ("Plan B — Silver Creek Limestone Project", [
            NOTICE,
            "Candidate: B — attractive production case with a deliberate synthetic shortcoming.",
            "Project: Silver Creek limestone mine; location: fictional district, Rajasthan.",
            "Submission type: illustrative mining plan. Status: synthetic educational data.",
            "Design basis: open-cast, mechanized extraction with a high-throughput crusher circuit.",
            "Proposed production: 0.80 million tonnes per year; the scenario describes strong utilization.",
            "Conceptual recoverable resource: 24 million tonnes; conceptual area: 48 ha.",
            "These quantities are invented for software testing and are not geological estimates.",
        ]),
        ("Operations and deliberate test gap", [
            "Bench height: 8 m; equipment list includes three excavators and ten haul trucks.",
            "The scenario emphasizes low unit cost and rapid ramp-up to rated production.",
            "Illustrative water demand: 72 KLD. Illustrative source estimate: 110 KLD.",
            "Dust suppression and routine PPE are mentioned; several monitoring details are brief.",
            "The document does not provide an emergency response plan or emergency contact chain.",
            "Synthetic test condition DEMO-MANDATORY-01: emergency response evidence is intentionally absent.",
            "This demo condition is not a statement about any actual statute or IBM rule.",
        ]),
        ("Closure interface", [
            "A broad statement says closure will be planned later, without milestones or cost estimates.",
            "No detailed progressive reclamation schedule is supplied in this candidate.",
            "The production advantage must never offset an unresolved mandatory demo condition.",
        ]),
    ],
    "Plan_C_Marble_Valley.pdf": [
        ("Plan C — Marble Valley Limestone Project", [
            NOTICE,
            "Candidate: C — incomplete and internally inconsistent demonstration case.",
            "Project: Marble Valley limestone mine; location: fictional district, Rajasthan.",
            "Submission type: illustrative mining plan. Status: synthetic educational data.",
            "The executive summary states proposed production is 0.42 million tonnes per year.",
            "The production table on the next page states 0.62 million tonnes per year.",
            "The submission does not reconcile these two production values.",
        ]),
        ("Unreconciled technical table", [
            "Parameter | Executive summary | Production table",
            "Annual production | 0.42 Mt | 0.62 Mt",
            "Lease area | not stated | 31 ha (unreferenced estimate)",
            "Recoverable resource | not stated | 9.0 Mt (calculation basis absent)",
            "Water demand | not stated | 40 KLD (source and units not explained)",
            "Mining sequence, equipment capacity and geological model are not supplied.",
        ]),
        ("Incomplete safeguards", [
            "No geotechnical basis, slope monitoring plan or blasting control details are included.",
            "Environmental monitoring is named but no parameters or sampling frequency are provided.",
            "No emergency response, progressive reclamation or final closure detail is supplied.",
            "Synthetic test condition DEMO-MANDATORY-01 is not evidenced in the submission.",
        ]),
    ],
    "Closure_Plan_Cedar_Ridge.pdf": [
        ("Cedar Ridge — Illustrative Mine Closure Plan", [
            NOTICE,
            "Submission type: synthetic mine-closure plan for software acceptance testing.",
            "This is not an actual mine, approved plan, statutory filing, or official source.",
            "The plan assumes progressive closure of exhausted sectors before final cessation.",
            "Final closure proposes safe backfilling where feasible and stabilization of remaining slopes.",
        ]),
        ("Rehabilitation, environment and safety", [
            "Topsoil is stored separately and reused for land rehabilitation.",
            "Afforestation uses locally suitable native species; survival is monitored annually.",
            "Runoff is routed through settling structures; post-closure water quality is monitored.",
            "Access is restricted around unstable excavations and hazardous infrastructure is removed.",
            "Post-mining land use is proposed as a mix of restored habitat and managed water storage.",
        ]),
        ("Financial provisions and monitoring", [
            "The plan proposes a closure cost estimate but does not include supporting rate calculations.",
            "A five-year monitoring period is proposed; responsibility after transfer is unspecified.",
            "Worker transition and community engagement are acknowledged but lack a funded schedule.",
            "These synthetic entries are not evidence of compliance with any actual closure rule.",
        ]),
    ],
}


def write_pdf(path: Path, sections: list[tuple[str, list[str]]]) -> None:
    doc = fitz.open()
    for title, lines in sections:
        page = doc.new_page(width=612, height=792)
        page.insert_text((48, 55), title, fontsize=17, fontname="helv")
        y = 92
        for line in lines:
            for wrapped in [line[i:i + 92] for i in range(0, len(line), 92)]:
                color = (0.65, 0.12, 0.12) if "FICTIONAL ACCEPTANCE FIXTURE" in wrapped else (0, 0, 0)
                page.insert_text((48, y), wrapped, fontsize=10, fontname="helv", color=color)
                y += 20
    doc.set_metadata({"title": path.stem.replace("_", " "),
                      "subject": "Fictional MineSage acceptance fixture; not an official submission"})
    doc.save(path)
    doc.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for filename, sections in DOCUMENTS.items():
        write_pdf(OUT / filename, sections)
    print(f"Created {len(DOCUMENTS)} clearly fictional scrutiny PDFs in {OUT}")


if __name__ == "__main__":
    main()
