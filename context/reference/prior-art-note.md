# Prior-Art Note

Started in Phase 1 (week 1) by Role C. No one writes "novel" or "state of the art" in any report until this note is complete (P15).

Areas to search (from project-context.md §32):
- Incomplete/uncertain urban drainage-network reconstruction
- Terrain-informed drainage-network auditing
- Uncertainty propagation from infrastructure mapping into hydraulic simulation
- Counterfactual flood diagnosis
- Surrogate modelling (including GNNs) for scenario exploration

## Status: first pass (2026-12-13, Role C). NOT complete; P15 stays in force

**How this pass was done:** web searches per topic (2026-12-13). Each entry below was checked against its abstract, landing page or search summary only. **Nobody has read the full texts yet.** Before an entry is cited in a report or added to `reference/sources.md`, a team member must read it and tick the "Read" column. Entries marked *secondary* were only seen quoted inside another paper. They need the original found and read.

**To finish this note:** read the Priority 1 papers in full, check the "how this relates to FloodTwin" lines against them, run a proper database search (Scopus / Web of Science / Google Scholar) with the search strings at the end, then rewrite the "What this means for our claims" section.

## Findings

### 1. Reconstructing incomplete or uncertain drainage networks

| Ref | What it does (from abstract/summary) | How it relates to FloodTwin | Read |
|---|---|---|---|
| Li et al. (2025), "Enhancing urban pluvial flood modeling through graph reconstruction of incomplete sewer networks", *HESS* 29, 5677. https://hess.copernicus.org/articles/29/5677/2025/ | Rebuilds the hydraulic parameters of an incomplete sewer network (flow direction, inverts) from a partial layout with outfalls plus a DEM, using a graph method. Then runs a hydraulic model (Yinchuan, China). Max-depth R² = 0.95 only when the full layout and regulated facilities were known. Recommends targeted field surveys in data-scarce areas. | **Closest prior work.** Same inputs as our Role A (partial layout + DEM). They *infer* the parameters, whereas we keep them as *uncertain ranges* plus an evidence status. Their review discussion warns that unconditioned urban DEMs carry errors into the network, which supports our P3. | ☐ **Priority 1** |
| Montalvo et al. (2024), "Urban pluvial flood modelling in the absence of sewer drainage network data: a physics-based approach", *J. Hydrology* 634, 131043. https://ruc.udc.es/dspace/handle/2183/35877 | Generates a *virtual* sewer network from open data and design standards, then runs 1D/2D Iber-SWMM. Validated against the real network on 4 storms in NW Spain. Sewer capacity and overflows strongly affect flood size. | Another way to handle missing data: design a plausible network. We instead audit the mapped one. Their finding that capacity matters supports varying capacity in our ensembles. | ☐ **Priority 1** |
| Hajibabaei et al. (2025), EGU25-6806 abstract. https://meetingorganizer.copernicus.org/EGU25/EGU25-6806.html | Graph-based recovery of missing sewer diameters and slopes. Reportedly works with up to 90 % of the data removed, keeping hydrodynamic behaviour. | A different approach that fills attributes from topology. Relevant to whether our `conduit_diameter_m` range could be narrowed. A conference abstract only; look for the journal version. | ☐ |
| Dobson et al. (2025), SWMManywhere, *Environmental Modelling & Software*. https://nora.nerc.ac.uk/id/eprint/539095/ | Workflow that builds synthetic SWMM networks from public data and runs sensitivity analysis. Finds sensitivity to every parameter, with no clearly defined values, and **recommends an uncertainty-driven approach**. | Independently supports our design choice to keep parameters as ranges (P2, P7). Also a possible open-source comparison point. | ☐ **Priority 1** |

### 2. Auditing drainage maps with terrain

| Ref | What it does | How it relates | Read |
|---|---|---|---|
| Li et al. (2025), above | Uses DEM gradients to infer flow direction. Notes this assumption fails on flat ground and with inaccurate DEMs. | Matches Role A's own finding (D-004: orientation on flat ground needed network-level logic). | ☐ |
| Synthetic storm-sewer networks from high-resolution DEMs for data-poor cities (2021, KoreaScience). https://koreascience.or.kr/article/CFKO202133450796752.page | Builds a drainage network from a DEM where no network data exist. | Uses terrain to *create* drains. We use it to *check* mapped drains, and we never treat terrain as proof (P3). | ☐ |

**Gap seen in this pass:** none of the results scored or audited a *published* drainage map, segment by segment, against independent evidence (terrain, imagery, observations) with categorical evidence labels. The searches found reconstruction and generation methods, not auditing. This is a **search result, not a novelty claim**. It needs a proper database search before anyone writes it in a report.

### 3. Carrying infrastructure and parameter uncertainty into hydraulic results

| Ref | What it does | How it relates | Read |
|---|---|---|---|
| Phoenix SWMM data-completeness study, *J. Hydrology* (2022). https://par.nsf.gov/servlets/purl/10356173 (authors to confirm) | Removes 5–75 % of attribute values (roughness, diameter, depth). Flood volume and duration can be over- or under-estimated depending on which attribute is missing. Results are more sensitive to gaps near the outfall than upstream. | Direct evidence that missing attributes change results. Its downstream-sensitivity finding suggests we report sensitivity by position in the network, not only globally. | ☐ **Priority 1** |
| Montalvo et al. (2024), EGU24-11521. https://meetingorganizer.copernicus.org/EGU24/EGU24-11521.html | Compares a full sewer model with simplified versions to see how network data quality affects pluvial flood modelling. | Related to Role B's `mapped_only` vs `with_all_connectors` comparison. | ☐ |
| Zhong et al. (2022), *Water* 15(1), 149. https://www.mdpi.com/2073-4441/15/1/149 | Morris screening → GLUE range narrowing → genetic-algorithm calibration of SWMM. | A practical template for our sensitivity step: screen with Morris before running Sobol on the factors that matter. | ☐ |
| Sun et al. (2014), GLUE with SWMM, Syracuse NY (*secondary*, quoted in Zhong et al.) | GLUE parameter uncertainty in an urban sewershed. | The standard GLUE reference for SWMM. Find the original. | ☐ |
| DREAM (MCMC) calibration of SWMM with rainfall input uncertainty, Guangzhou (2023), *Frontiers in Ecology and Evolution*. https://www.frontiersin.org/journals/ecology-and-evolution/articles/10.3389/fevo.2023.1212501 | Bayesian calibration that treats rainfall input and parameter uncertainty together. | Supports keeping `rainfall_scale` as an uncertain factor. A Bayesian upgrade is P2 ("research extension") in our plan, not core. | ☐ |

**Gap seen in this pass:** most SWMM uncertainty studies sample *hydrological* parameters (roughness, infiltration, imperviousness). Few treat *whether the mapped network itself is correct* (capacity, blockage, missing connections, evidence status) as an uncertain input. The data-completeness study above is the closest. A search result, not a novelty claim.

### 4. Counterfactual diagnosis and attribution of flooding

| Ref | What it does | How it relates | Read |
|---|---|---|---|
| AutoCF (2026), arXiv 2609.35753. https://arxiv.org/abs/2609.35753 | Compound-flood simulation with a **full factorial** split of coastal, rain and river contributions, plus Shapley attribution and interaction terms. | **Same method as our Phase 4 interaction analysis** (2^k factorial, interaction = combined − sum of singles, Shapley for larger k). Applied to compound drivers, not drainage infrastructure factors. A preprint. | ☐ **Priority 1** |
| Storyline attribution of TC Idai flooding (2026), *NHESS* 26, 1417. https://nhess.copernicus.org/articles/26/1417/2026/ | Factual vs counterfactual runs with climate trends removed from rain, wind and sea level. Each driver's share differs depending on whether you measure volume, extent or damage. | A reminder that "which factor dominates" depends on the output metric. We should report ΔFlood for several outputs. Climate attribution, not drainage. | ☐ |
| Counterfactual rainfall scenarios in an urban hydrodynamic model, Jinan (2025), *J. Hydrology: Regional Studies*. https://library.kab.ac.ug/Record/doaj-art-fa0b9aaa349345e18b60c34b6811cb48 | Transposed storms and design storms in a city model. Terrain makes cities respond differently to the same rain. | Urban counterfactuals, but rainfall only: no capacity or blockage factors. | ☐ |
| Upper Lubigi catchment, Kampala: sediment and solid-waste blockage plus extreme rain (date/venue to confirm). https://iawd.at//files/Image/library/vod/images/Water_Science_amp_Technology_article.pdf | Near-complete blockage of 3 culverts increased flooding. Short, intense storms were worse than long, light ones. | Blockage as a scenario factor in a data-scarce tropical city. Close to our blockage counterfactuals. | ☐ |
| Grated-inlet clogging in a 1D/2D town model, Zaragoza. https://zaguan.unizar.es/record/164077/files/texto_completo.pdf | Inlet clogging significantly increases surface flood hazard. Tested on 4 synthetic storms. | Supports blockage as a factor. Note that inlet clogging (surface) differs from conduit blockage (our `blockage_fraction`). | ☐ |

**Gap seen in this pass:** no result combined **drainage-infrastructure factors** (capacity, blockage, missing connections) in a **factorial / interaction design** at observed flood locations. Factorial attribution exists for compound drivers (AutoCF), and blockage scenarios exist one at a time. A search result, not a novelty claim.

### 5. Surrogate models (incl. GNNs) for drainage scenarios

| Ref | What it does | How it relates | Read |
|---|---|---|---|
| Zhang et al. (2024), "Graph neural network-based surrogate modelling for real-time hydraulic prediction of urban drainage networks", *Water Research*; arXiv 2404.10324. https://arxiv.org/abs/2404.10324 | GNN surrogate of SWMM flow routing with **physics-guided constraints (flow balance, flooding occurrence)**. Shunqing network: 105 manholes, 8 outfalls, 131 conduits. More accurate than a plain NN for the same training epochs. | **Directly overlaps our planned GNN** (physics-guided loss, similar network size to Domlur's 69 nodes). So we must **not** present a physics-guided drainage GNN as new (matches "claims we must never make"). Our contribution can only be the break-even cost accounting for scenario exploration. | ☐ **Priority 1** |
| Garzón et al. (2024), *Water Research*: auto-regressive GNN metamodel for nodal depths, transferable across storm water systems (*secondary*: seen in search summaries, no URL) | Autoregressive GNN, focused on transferability and data efficiency. | Baseline architecture to compare against. Find the paper. | ☐ |
| Garzón et al. (2026), *Water Research* follow-up (*secondary*) | Which architecture choices matter (layer type, depth, prediction window). | Use it to keep our GNN design small and justified. Find the paper. | ☐ |
| Zandsalimi et al. (2025), GNN-SWS, EGUsphere preprint. https://egusphere.copernicus.org/preprints/2025/egusphere-2025-3655/ | End-to-end spatiotemporal GNN surrogate without precomputed runoff. "Pushforward" training for long-horizon stability. | Training tricks for us if we predict time series. Our plan predicts per-event summaries (flood volume, surcharge), which is simpler. | ☐ |
| Physics-informed GNNs for coupled 1D/2D urban flood simulation (FAU, ongoing project). https://lme.tf.fau.de/?p=28625 | Aims at seconds-scale predictions where coupled models take hours. | Their speed-up argument rests on *coupled 1D/2D* models taking hours. Our SWMM-only runs take ~3–6 s each (Role B synthetic verification), so a break-even may not exist for us. Report that honestly (P10). | ☐ |

**What this pass did not find:** a paper reporting the **total-cost break-even** (training data + training + inference + re-verification vs direct SWMM) for a drainage GNN. Papers report speed-ups per run instead. A search result, not a novelty claim.

## What this means for our claims (provisional, revise after full reading)

- **Do not claim:** that reconstructing or inferring drainage networks from DEMs is new (Li 2025, Montalvo 2024). Do not claim that physics-guided GNN surrogates for SWMM are new (Zhang 2024). Do not claim that factorial or Shapley flood attribution is new (AutoCF).
- **Possibly distinctive (verify first, use neutral wording):** (a) segment-level *auditing* of a public drainage map with categorical evidence labels instead of inferred values; (b) treating map correctness (evidence status, blockage, connectors) as uncertain SWMM inputs; (c) a factorial interaction analysis of infrastructure factors at observed flood locations; (d) a full-cost break-even analysis for the GNN. Each of these is only "not found in a first web search".
- **Design implications already useful now:** run Morris screening before Sobol (Zhong 2022). Report sensitivity by network position (Phoenix study). Report ΔFlood for several output metrics (TC Idai study). Expect a small break-even advantage for the GNN, or none, on a 69-node network.

## Search strings for the proper database pass

- `("sewer network" OR "storm drain*" OR "drainage network") AND (incomplete OR missing OR uncertain) AND (reconstruct* OR infer*)`
- `("drainage map" OR "drainage network") AND (audit OR verification OR "data quality") AND (DEM OR terrain OR imagery)`
- `SWMM AND (uncertainty OR "Monte Carlo" OR GLUE OR Sobol) AND (blockage OR capacity OR "network data")`
- `(urban flood*) AND (counterfactual OR attribution OR factorial OR Shapley) AND (drainage OR sewer)`
- `("graph neural network" OR GNN OR surrogate) AND (SWMM OR "urban drainage") AND (computational cost OR speed-up OR "break-even")`
