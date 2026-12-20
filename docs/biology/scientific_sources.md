# Джерела

Лише те, на що спираються правила та формулювання P3. Версії та адреси даних — у `bonus_methodology.md`, розділ 2.

## Метод Cell Painting

- Bray M-A et al. Cell Painting, a high-content image-based assay for morphological profiling using multiplexed fluorescent dyes. *Nature Protocols* 2016. doi:10.1038/nprot.2016.105. Звідки: склад барвників і каналів; AGP об'єднує актин, апарат Гольджі та мембрану; тубулін не забарвлюється.
- Cimini BA et al. Optimizing the Cell Painting assay for image-based profiling. *Nature Protocols* 2023. doi:10.1038/s41596-023-00840-9. Звідки: актуальна версія протоколу, використана в JUMP.
- Caicedo JC et al. Data-analysis strategies for image-based cell profiling. *Nature Methods* 2017. doi:10.1038/nmeth.4397. Звідки: нормування на контроль того самого планшета; навіщо порівнювати всередині планшета.

## Референсні набори

- Way GP et al. Morphology and gene expression profiling provide complementary information for mapping cell state. *Cell Systems* 2022. doi:10.1016/j.cels.2022.10.001. LINCS Cell Painting, A549, 48 год, шість доз.
- Natoli T et al. broadinstitute/lincs-cell-painting. Zenodo 2021. doi:10.5281/zenodo.5008187. Профілі та лічильники клітин LINCS.
- Chandrasekaran SN et al. JUMP Cell Painting dataset: morphological impact of 136,000 chemical and genetic perturbations. bioRxiv 2023 (у поточній версії препринту назву змінено на «JUMP Cell Painting chemical dataset: Morphological map of 115,796 compounds in human cells»). doi:10.1101/2023.03.23.534023. JUMP cpg0016, U2OS, 48 год.
- Weisbart E et al. Cell Painting Gallery: an open resource for image-based profiling. *Nature Methods* 2024. doi:10.1038/s41592-024-02399-z. Сховище, з якого взято обидва набори.
- Corsello SM et al. The Drug Repurposing Hub. *Nature Medicine* 2017. doi:10.1038/nm.4306. Анотації механізму для речовин LINCS.

## Що не взято з літератури

- Очікувані знаки для класів A–E не бралися зі статей чи підручників. Вони обчислені із самих даних LINCS і JUMP відносно DMSO того самого планшета (`reference_signs.csv`).
- Твердження про механізм X спираються лише на цю звірку та позначені як попередні (`moa.md`).

## Чого в джерелах немає

- Референсних профілів на MDA-MB-231.
- Опису того, що програма Enamine виділяє як Organelles, Organelles 1 та Organelles 2.
- Концентрацій X: рівні EC20, EC50 та EC80 задані організаторами за окремим тестом життєздатності.

## Bonus X, joint-1: література та аудит джерел (19.12.2026)

Позначки глибини перевірки: **✔п** — відкрито сторінку або повний текст; **✔а** — прочитано анотацію (Crossref, Europe PMC, PubMed); **◐** — підтверджено лише бібліографічний запис, зміст не читався. Повторно звірено з Crossref у цій сесії: Way 2022, SPACe 2024, Seal 2026, Gizatullin 2006, Fingar 2002, Bozko 2002, Sutherland 2011. Не відкрито: повний текст Sutherland 2011 (HTTP 403) і nature.com напряму. Твердження «трійка „ядро↑, mean DNA↓, клітина↑“» — емпірична знахідка проєкту, у літературі такої сигнатури не знайдено. Подробиці аудиту референсів (клітинна лінія, дози, час, визначення ознак, анотація 22 речовин), критерії включення додаткових наборів і перелік неперевіреного — у звіті `Bonus-X-Scientific-Report.md` комплекту.

### Список

**Метод і дані**
- R1 ◐ Bray M-A et al. *Cell Painting, a high-content image-based assay for morphological profiling using multiplexed fluorescent dyes.* Nat Protoc 2016;11:1757–1774. https://doi.org/10.1038/nprot.2016.105 — протокол; у сесії перевірено лише запис і канальну схему із завдання.
- R2 ◐ Cimini BA et al. *Optimizing the Cell Painting assay for image-based profiling.* Nat Protoc 2023;18:1981–2013. https://doi.org/10.1038/s41596-023-00840-9
- R3 ✔п Way GP et al. *Morphology and gene expression profiling provide complementary information for mapping cell state.* Cell Syst 2022;13:911–923.e9. https://doi.org/10.1016/j.cels.2022.10.001 (PMC10246468) — LINCS, A549, 48 год, 6 доз 0,04–10 мкМ, мітки MoA з Drug Repurposing Hub, медіанне агрегування, другий батч A549/MCF7/U2OS 6/24/48 год; «не спостерігали високої клітинної смерті» на цих дозах; у тексті 1 327 речовин і контролів (README репозиторію: 1 571 речовина — розбіжність).
- R4 ✔п Chandrasekaran SN et al. *Three million images and morphological profiles of cells treated with matched chemical and genetic perturbations.* Nat Methods 2024;21:1114–1121. https://doi.org/10.1038/s41592-024-02241-6 (cpg0000 пілот: U2OS та A549, 24 і 48 год, 5 мкМ, 1 000 клітин/лунка).
- R5 ✔п Chandrasekaran SN et al. *JUMP Cell Painting chemical dataset: Morphological map of 115,796 compounds in human cells* (кол. «…136,000 chemical and genetic perturbations»), bioRxiv 2023, v3. https://doi.org/10.1101/2023.03.23.534023 — U2OS, 48 год, 10 мкМ, source_7 0,625 мкМ (виключено з основного аналізу), TARGET2 5 мкМ, залежність від щільності клітин.
- R6 ✔а Wawer MJ et al. PNAS 2014;111:10911–10916. https://doi.org/10.1073/pnas.1410933111 — профілювання >30 000 сполук для побудови бібліотек.
- R7 ✔а Gustafsdottir SM et al. *Multiplex cytological profiling assay to measure diverse cellular states.* PLoS ONE 2013;8:e80999. https://doi.org/10.1371/journal.pone.0080999
- R8 ✔а Caie PD et al. *High-content phenotypic profiling of drug response signatures across distinct cancer cells.* Mol Cancer Ther 2010;9:1913–1926. https://doi.org/10.1158/1535-7163.MCT-09-1148 — MCF7 дикого типу та мутантний p53, Ovcar3, MiaPaCa2 (набір у Gallery: cpg0010 = BBBC021).
- R9 ✔а Ljosa V et al. *Comparison of methods for image-based profiling…* SLAS Discov 2013;18:1321–1329. https://doi.org/10.1177/1087057113503553 — гетерогенна відповідь клітин.
- R10 ◐ Ljosa V, Sokolnicki KL, Carpenter AE. *Annotated high-throughput microscopy image sets for validation.* Nat Methods 2012;9:637. https://doi.org/10.1038/nmeth.2083
- R11 ◐ Caicedo JC et al. *Data-analysis strategies for image-based cell profiling.* Nat Methods 2017;14:849–863. https://doi.org/10.1038/nmeth.4397
- R12 ✔п Stossi F et al. *SPACe…* Nat Commun 2024;15:10170. https://doi.org/10.1038/s41467-024-54264-4 (PMC11585637)
- R13 ✔п Seal S et al. *Counting cells can accurately predict small-molecule bioactivity benchmarks.* Nat Commun 2026;17. https://doi.org/10.1038/s41467-026-68725-5 (PMC12988037)
- R14 ✔а Seal S et al. *Cell Painting: a decade of discovery and innovation in cellular imaging.* Nat Methods 2025:254–268. https://doi.org/10.1038/s41592-024-02528-8
- R15 ✔п Dahlin JL et al. *Reference compounds for characterizing cellular injury in high-content cellular morphology assays.* Nat Commun 2023;14:1364. https://doi.org/10.1038/s41467-023-36829-x (PMC10011410)
- R16 ✔а Sutherland JJ et al. *A robust high-content imaging approach for probing the mechanism of action and phenotypic outcomes of cell-cycle modulators.* Mol Cancer Ther 2011;10:242–254. https://doi.org/10.1158/1535-7163.MCT-10-0720
- R17 ✔а Akbarzadeh M et al. *Morphological profiling by means of the Cell Painting assay enables identification of tubulin-targeting compounds.* Cell Chem Biol 2022;29:1053–1064. https://doi.org/10.1016/j.chembiol.2021.12.009

**A**
- R18 ✔а Jordan MA et al. *Mechanism of mitotic block and inhibition of cell proliferation by taxol at low concentrations.* PNAS 1993;90:9552–9556. https://doi.org/10.1073/pnas.90.20.9552
- R19 ◐ Jordan MA, Wilson L. *Microtubules as a target for anticancer drugs.* Nat Rev Cancer 2004;4:253–265. https://doi.org/10.1038/nrc1317
- R20 ✔а Vasquez RJ et al. *Nanomolar concentrations of nocodazole alter microtubule dynamic instability…* Mol Biol Cell 1997;8:973–985. https://doi.org/10.1091/mbc.8.6.973
- R21 ✔а Gascoigne KE, Taylor SS. *Cancer cells display profound intra- and interline variation following prolonged exposure to antimitotic drugs.* Cancer Cell 2008;14:111–122. https://doi.org/10.1016/j.ccr.2008.07.002
- R22 ✔а Brito DA, Rieder CL. *Mitotic checkpoint slippage in humans occurs via cyclin B destruction in the presence of an active checkpoint.* Curr Biol 2006;16:1194–1200. https://doi.org/10.1016/j.cub.2006.04.043
- R23 ◐ Mitchison TJ. *The proliferation rate paradox in antimitotic chemotherapy.* Mol Biol Cell 2012;23:1–6. https://doi.org/10.1091/mbc.e10-04-0335 (до висновку не входить)

**B**
- R43 ✔п Marks PA. *The clinical development of histone deacetylase inhibitors as targeted anticancer drugs.* Expert Opin Investig Drugs 2010;19:1049–1066 (PMC4077324).
- R44 ✔п Rani H, Ganai SA, Mahadevan V. *Histone deacetylase inhibitors orchestrate epigenetic signalling and alter the nucleoporins and nuclear envelope in cervical cancer.* Transl Oncol 2025;61:102510 (PMC12496249).
- R45 ✔а Cimini D et al. *Histone hyperacetylation in mitosis prevents sister chromatid separation…* Mol Biol Cell 2003;14:3821–3833. https://doi.org/10.1091/mbc.e03-01-0860
- R46 ✔а Nandakumar V et al. *Vorinostat differentially alters 3D nuclear structure of cancer and non-cancerous esophageal cells.* Sci Rep 2016;6:30593. https://doi.org/10.1038/srep30593

**C**
- R24 ◐ Pommier Y et al. *DNA topoisomerases and their poisoning by anticancer and antibacterial drugs.* Chem Biol 2010;17:421–433. https://doi.org/10.1016/j.chembiol.2010.04.012
- R25 ◐ Hsiang YH et al. *Camptothecin induces protein-linked DNA breaks via mammalian DNA topoisomerase I.* J Biol Chem 1985;260:14873–14878. https://doi.org/10.1016/s0021-9258(17)38654-4
- R26 ✔а Bozko P et al. *Influence of G2 arrest on the cytotoxicity of DNA topoisomerase inhibitors toward human carcinoma cells with different p53 status.* Acta Biochim Pol 2002;49:109–119. https://doi.org/10.18388/abp.2002_3827
- R27 ✔а te Poele RH et al. *DNA damage is able to induce senescence in tumor cells in vitro and in vivo.* Cancer Res 2002;62:1876–1883. https://pubmed.ncbi.nlm.nih.gov/11912168/
- R28 ✔а Chang BD et al. *A senescence-like phenotype distinguishes tumor cells that undergo terminal proliferation arrest after exposure to anticancer agents.* Cancer Res 1999;59:3761–3767. https://pubmed.ncbi.nlm.nih.gov/10446993/
- R29 ✔а Roninson IB. *Tumor cell senescence in cancer treatment.* Cancer Res 2003;63:2705–2715. https://pubmed.ncbi.nlm.nih.gov/12782571/

**D**
- R31 ✔а Gizatullin F et al. *The Aurora kinase inhibitor VX-680 induces endoreduplication and apoptosis preferentially in cells with compromised p53-dependent postmitotic checkpoint function.* Cancer Res 2006;66:7668–7677. https://doi.org/10.1158/0008-5472.CAN-05-3353
- R32 ✔а Wilkinson RW et al. *AZD1152, a selective inhibitor of Aurora B kinase, inhibits human tumor xenograft growth by inducing apoptosis.* Clin Cancer Res 2007;13:3682–3688. https://doi.org/10.1158/1078-0432.CCR-06-2979
- R33 ✔а Huck JJ et al. *MLN8054, an inhibitor of Aurora A kinase, induces senescence in human tumor cells both in vitro and in vivo.* Mol Cancer Res 2010;8:373–384. https://doi.org/10.1158/1541-7786.MCR-09-0300
- R34 ✔а Sadaie M et al. *Cell-based screen for altered nuclear phenotypes reveals senescence progression in polyploid cells after Aurora kinase B inhibition.* Mol Biol Cell 2015;26:2971–2985. https://doi.org/10.1091/mbc.e15-01-0003
- R35 ✔а Lénárt P et al. *The small-molecule inhibitor BI 2536 reveals novel insights into mitotic roles of polo-like kinase 1.* Curr Biol 2007;17:304–315. https://doi.org/10.1016/j.cub.2006.12.046
- R36 ✔а Steegmaier M et al. *BI 2536, a potent and selective inhibitor of polo-like kinase 1, inhibits tumor growth in vivo.* Curr Biol 2007;17:316–322. https://doi.org/10.1016/j.cub.2006.12.037
- R37 ◐ Rudolph D et al. *BI 6727 (volasertib)…* Clin Cancer Res 2009;15:3094–3102. https://doi.org/10.1158/1078-0432.CCR-08-2445
- R38 ✔а Harrington EA et al. *VX-680, a potent and selective small-molecule inhibitor of the Aurora kinases…* Nat Med 2004;10:262–267. https://doi.org/10.1038/nm1003
- R39 ✔а Ciceri P et al. *Dual kinase-bromodomain inhibitors for rationally designed polypharmacology.* Nat Chem Biol 2014;10:305–312. https://doi.org/10.1038/nchembio.1471
- R40 ✔а Anastassiadis T et al. *Comprehensive assay of kinase catalytic activity reveals features of kinase inhibitor selectivity.* Nat Biotechnol 2011;29:1039–1045. https://doi.org/10.1038/nbt.2017 (загальна картина проміскуїтету кіназних інгібіторів; конкретно тозасертиб в абстракті не названо)
- R41 ◐ Hauf S et al. *The small molecule Hesperadin reveals a role for Aurora B…* J Cell Biol 2003;161:281–294. https://doi.org/10.1083/jcb.200208092
- R42 ◐ Sells TB et al. *MLN8054 and Alisertib (MLN8237): Discovery of selective oral Aurora A inhibitors.* ACS Med Chem Lett 2015;6:630–634. https://doi.org/10.1021/ml500409n

**E**
- R47 ✔а Fingar DC et al. *Mammalian cell size is controlled by mTOR and its downstream targets S6K1 and 4EBP1/eIF4E.* Genes Dev 2002;16:1472–1487. https://doi.org/10.1101/gad.995802
- R48 ◐ Hay N, Sonenberg N. *Upstream and downstream of mTOR.* Genes Dev 2004;18:1926–1945. https://doi.org/10.1101/gad.1212704
- R49 ✔а Schneider-Poetsch T et al. *Inhibition of eukaryotic translation elongation by cycloheximide and lactimidomycin.* Nat Chem Biol 2010;6:209–217. https://doi.org/10.1038/nchembio.304
- R50 ✔а Garreau de Loubresse N et al. *Structural basis for the inhibition of the eukaryotic ribosome.* Nature 2014;513:517–522. https://doi.org/10.1038/nature13737
- R51 ◐ Fresno M, Jiménez A, Vázquez D. *Inhibition of translation in eukaryotic systems by harringtonine.* Eur J Biochem 1977;72:323–330. https://doi.org/10.1111/j.1432-1033.1977.tb11256.x
- R52 ◐ Chresta CM et al. *AZD8055 is a potent, selective, and orally bioavailable ATP-competitive mTOR kinase inhibitor…* Cancer Res 2010;70:288–298. https://doi.org/10.1158/0008-5472.CAN-09-1751
- R53 ◐ Thoreen CC et al. *An ATP-competitive mammalian target of rapamycin inhibitor reveals rapamycin-resistant functions of mTORC1.* J Biol Chem 2009;284:8023–8032. https://doi.org/10.1074/jbc.M900301200

**Інше**
- R54 ◐ Roukos V et al. *Cell cycle staging of individual cells by fluorescence microscopy.* Nat Protoc 2015;10:334–348. https://doi.org/10.1038/nprot.2015.016
- R55 ✔а Jevtić P et al. *Sizing and shaping the nucleus: mechanisms and significance.* Curr Opin Cell Biol 2014;26:16–27. https://doi.org/10.1016/j.ceb.2014.01.003 — розмір ядра регулюється; рак стадіюють за збільшенням ядер.
- R56 ✔а Neve RM et al. *A collection of breast cancer cell lines for the study of functionally distinct cancer subtypes.* Cancer Cell 2006;10:515–527. https://doi.org/10.1016/j.ccr.2006.10.008 (підтип MDA-MB-231 — UNVERIFIED)
- R57 ✔п Cellosaurus: CVCL_0062 (MDA-MB-231), CVCL_0023 (A-549), CVCL_0042 (U2OS), CVCL_0031 (MCF-7). https://www.cellosaurus.org/
- R58 ✔а Warchal SJ et al. *Evaluation of machine learning classifiers to predict compound mechanism of action when transferred across distinct cell lines.* SLAS Discov 2019;24:224–233. https://doi.org/10.1177/2472555218820805
- R59 ◐ Weisbart E et al. *Cell Painting Gallery…* Nat Methods 2024;21:1775–1777. https://doi.org/10.1038/s41592-024-02399-z
- R60 ◐ Corsello SM et al. *The Drug Repurposing Hub…* Nat Med 2017;23:405–408. https://doi.org/10.1038/nm.4306
- R61 ✔а Seo C et al. *Predicting DNA damage response using synthetic cell painting profiles and experimental analysis.* iScience 2026;115000. https://doi.org/10.1016/j.isci.2026.115000 — CP-моделі передбачали індуктори DDR; підтвердження γH2AX (у розділі 8 як аргумент на користь γH2AX-перевірки).
- R62 ✔п CellProfiler 4.2.4 manual, Measurement modules. https://cellprofiler-manual.s3.amazonaws.com/CellProfiler-4.2.4/modules/measurement.html
- R63 ✔п LINCS репозиторій: https://github.com/broadinstitute/lincs-cell-painting (коміт 0618701); таблиці `profiles/cell_count/*_metadata_cell_count_summary.tsv.gz`.
- R66 ✔п JUMP `jump_metadata_augmented.duckdb`, таблиці `cell_counts`, `well`, `plate`, `repurposing_hub_annotations` (читання віддалено через DuckDB, без повного завантаження).
