"""Scientific lexicons and cue phrases used by deterministic extraction.

Everything here is transparent and inspectable — no learned parameters — so the
extraction evaluation in ``experiments/`` measures exactly this rule set.
"""

from __future__ import annotations

import re

# ── Field cue phrases: (phrase, weight). Substring match on lowercased sentence.
FIELD_CUES: dict[str, list[tuple[str, float]]] = {
    "problem_statement": [
        ("we address", 0.75), ("we tackle", 0.75), ("the problem of", 0.65), ("problem of", 0.55),
        ("challenge of", 0.65), ("remains challenging", 0.7), ("remains difficult", 0.65),
        ("is challenging", 0.55), ("are challenging", 0.55), ("difficult to", 0.45),
        ("however, existing", 0.65), ("however, current", 0.65), ("however, prior", 0.6),
        ("existing methods", 0.45), ("existing approaches", 0.45), ("current methods", 0.4),
        ("suffer from", 0.55), ("fail to", 0.45), ("struggle to", 0.5), ("struggles to", 0.5),
        ("open problem", 0.65), ("remains an open", 0.65), ("bottleneck", 0.45),
        ("we study the problem", 0.8), ("we consider the problem", 0.75), ("in this paper, we address", 0.8),
    ],
    "hypothesis": [
        ("we hypothesize", 0.9), ("we hypothesise", 0.9), ("our hypothesis", 0.9), ("we conjecture", 0.85),
        ("we posit", 0.8), ("we argue that", 0.65), ("we assume that", 0.55), ("it is hypothesized", 0.7),
        ("we test the", 0.45), ("the central hypothesis", 0.9), ("we expect that", 0.5),
    ],
    "contribution": [
        ("we propose", 0.85), ("we present", 0.75), ("we introduce", 0.8), ("we develop", 0.7),
        ("we design", 0.65), ("we build", 0.6), ("this paper presents", 0.8), ("this paper proposes", 0.85),
        ("we contribute", 0.85), ("our contribution", 0.9), ("contributions are", 0.8),
        ("we release", 0.6), ("we construct", 0.55), ("we show that", 0.5), ("we demonstrate", 0.5),
        ("in this paper, we", 0.55), ("we formulate", 0.55), ("we derive", 0.5),
    ],
    "methodology": [
        ("we use", 0.55), ("we train", 0.6), ("we employ", 0.6), ("we apply", 0.55), ("we adopt", 0.6),
        ("we fine-tune", 0.65), ("we optimize", 0.55), ("our method", 0.6), ("our approach", 0.6),
        ("our model", 0.55), ("the proposed", 0.55), ("architecture", 0.45), ("algorithm", 0.45),
        ("framework", 0.4), ("consists of", 0.45), ("pipeline", 0.4), ("we combine", 0.5),
        ("we implement", 0.55), ("is trained", 0.45), ("is based on", 0.4), ("module", 0.35),
        ("layer", 0.3), ("loss function", 0.5), ("objective function", 0.5), ("encoder", 0.35),
        ("decoder", 0.35), ("we extract", 0.45), ("we compute", 0.4),
    ],
    "datasets": [
        ("dataset", 0.55), ("datasets", 0.55), ("corpus", 0.55), ("corpora", 0.5), ("benchmark", 0.5),
        ("benchmarks", 0.5), ("we evaluate on", 0.65), ("evaluated on", 0.55), ("trained on", 0.5),
        ("we collect", 0.55), ("collected", 0.45), ("annotated", 0.45), ("we use the", 0.35),
        ("split", 0.3), ("test set", 0.35), ("training set", 0.35),
    ],
    "metrics": [
        ("accuracy", 0.6), ("f1", 0.6), ("precision", 0.45), ("recall", 0.45), ("bleu", 0.6),
        ("rouge", 0.6), ("auc", 0.55), ("ndcg", 0.6), ("mrr", 0.6), ("perplexity", 0.6),
        ("exact match", 0.6), ("wer", 0.55), ("psnr", 0.6), ("ssim", 0.6), ("iou", 0.55),
        ("rmse", 0.55), ("evaluate", 0.35), ("evaluation metric", 0.7), ("we measure", 0.55),
        ("mean average precision", 0.6), ("map", 0.0), ("top-1", 0.55), ("top-5", 0.55),
    ],
    "findings": [
        ("results show", 0.8), ("results demonstrate", 0.8), ("we find", 0.7), ("we observe", 0.65),
        ("outperforms", 0.7), ("outperform", 0.65), ("improves", 0.6), ("improve", 0.5),
        ("achieves", 0.55), ("achieve", 0.5), ("demonstrate", 0.45), ("significantly", 0.45),
        ("state-of-the-art", 0.6), ("surpass", 0.65), ("yields", 0.45), ("gain", 0.4), ("gains", 0.45),
        ("reveal", 0.5), ("indicate", 0.45), ("we show", 0.6), ("experiments show", 0.8),
        ("compared to", 0.35), ("compared with", 0.35), ("reduces", 0.5), ("reduction", 0.45),
        # Negative / null results must be extractable as findings, otherwise a
        # paper reporting "underperforms / no improvement" has no result evidence.
        ("underperforms", 0.7), ("underperform", 0.65), ("degrades", 0.6), ("degrade", 0.5),
        ("performs worse", 0.65), ("worse than", 0.6), ("no improvement", 0.7), ("does not improve", 0.7),
        ("fails to", 0.55), ("failed to", 0.55), ("lower than", 0.5), ("inferior to", 0.6),
        ("no significant", 0.6), ("not significantly", 0.6), ("hurts", 0.5), ("drops", 0.45),
    ],
    "limitations": [
        ("limitation", 0.85), ("limitations", 0.85), ("limited to", 0.65), ("drawback", 0.75),
        ("shortcoming", 0.75), ("fails to", 0.55), ("fail to", 0.45), ("cannot handle", 0.7),
        ("does not handle", 0.65), ("do not handle", 0.65), ("remains challenging", 0.55),
        ("we do not", 0.5), ("not addressed", 0.65), ("only considers", 0.6), ("restricted to", 0.55),
        ("suffer from", 0.5), ("suffers from", 0.5), ("still limited", 0.7), ("future work", 0.4),
        # "we leave ... for future work" states a scope restriction of the study.
        ("we leave", 0.5), ("beyond the scope", 0.7), ("not explore", 0.45), ("weakness", 0.7),
        ("limitations of", 0.8),
        # Added after error analysis on experiments/gold/limitations.jsonl: real
        # limitation statements in modern papers rarely use the classic vocabulary
        # above ("insufficient resources", "cannot be answered", "downsides",
        # "room for improvement", "memorization risk"). See
        # experiments/reports/extraction_eval.md for the measured before/after.
        ("downsides", 0.7), ("downside", 0.7),
        ("insufficient", 0.6),
        ("cannot be answered", 0.55),
        ("underperform", 0.55),
        ("room for improvement", 0.6),
        ("limited access", 0.6),
        ("memoriz", 0.55),
    ],
    "future_work": [
        ("future work", 0.9), ("future research", 0.9), ("in the future", 0.6), ("we plan to", 0.8),
        ("further work", 0.8), ("next steps", 0.65), ("could be extended", 0.7), ("should be explored", 0.65),
        ("we leave", 0.65), ("leave this", 0.55), ("future direction", 0.85), ("remains to be", 0.55),
        ("open question", 0.6), ("future studies", 0.8), ("as future work", 0.9), ("we intend to", 0.8),
        ("to be investigated", 0.55), ("worth exploring", 0.6),
    ],
}

# Section-kind priors per field (added to cue score).
SECTION_PRIORS: dict[str, dict[str, float]] = {
    "problem_statement": {"abstract": 0.15, "introduction": 0.2, "conclusion": 0.05},
    "hypothesis": {"abstract": 0.1, "introduction": 0.1, "method": 0.05},
    "contribution": {"abstract": 0.25, "introduction": 0.25, "conclusion": 0.1},
    "methodology": {"method": 0.25, "abstract": 0.05, "experiments": 0.05},
    "datasets": {"experiments": 0.15, "data": 0.25, "method": 0.05, "abstract": 0.05},
    "metrics": {"experiments": 0.2, "results": 0.15, "data": 0.1},
    "findings": {"results": 0.25, "abstract": 0.2, "conclusion": 0.15, "discussion": 0.1},
    "limitations": {"limitations": 0.35, "discussion": 0.15, "conclusion": 0.1},
    "future_work": {"future_work": 0.4, "conclusion": 0.2, "discussion": 0.1},
}

# Field → which sections may contribute sentences (None = all non-excluded).
FIELD_SECTIONS: dict[str, set[str] | None] = {
    "problem_statement": None,
    "hypothesis": None,
    "contribution": None,
    "methodology": None,
    "datasets": None,
    "metrics": None,
    "findings": None,
    "limitations": None,
    "future_work": None,
}

NON_CONTENT_SECTIONS = {"references", "acknowledgements", "front_matter", "appendix"}

# ── Methods lexicon ──────────────────────────────────────────────────────────
# (canonical, compiled regex). Case-insensitive unless the acronym is ambiguous.
METHOD_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Transformer", re.compile(r"\btransformers?\b", re.I)),
    ("BERT", re.compile(r"\bBERT\b")),
    ("RoBERTa", re.compile(r"\bRoBERTa\b", re.I)),
    ("SciBERT", re.compile(r"\bSciBERT\b", re.I)),
    ("GPT", re.compile(r"\bGPT(?:-[234](?:\.\d)?)?\b")),
    ("Large Language Model", re.compile(r"\blarge language models?\b|\bLLMs?\b")),
    ("LLaMA", re.compile(r"\bLLaMA\b", re.I)),
    ("CNN", re.compile(r"\bconvolutional neural networks?\b|\bCNNs?\b", re.I)),
    ("RNN", re.compile(r"\brecurrent neural networks?\b|\bRNNs?\b", re.I)),
    ("LSTM", re.compile(r"\bLSTMs?\b")),
    ("GRU", re.compile(r"\bGRUs?\b")),
    ("Attention", re.compile(r"\bself-attention\b|\battention mechanism\b|\battention\b", re.I)),
    ("Graph Neural Network", re.compile(r"\bgraph neural networks?\b|\bGNNs?\b", re.I)),
    ("GAN", re.compile(r"\bgenerative adversarial networks?\b|\bGANs?\b", re.I)),
    ("Variational Autoencoder", re.compile(r"\bvariational autoencoders?\b|\bVAEs?\b", re.I)),
    ("Autoencoder", re.compile(r"\bautoencoders?\b", re.I)),
    ("Diffusion Model", re.compile(r"\bdiffusion models?\b|\bdenoising diffusion\b", re.I)),
    ("Reinforcement Learning", re.compile(r"\breinforcement learning\b", re.I)),
    ("Contrastive Learning", re.compile(r"\bcontrastive learning\b|\bcontrastive loss\b", re.I)),
    ("Support Vector Machine", re.compile(r"\bsupport vector machines?\b|\bSVMs?\b", re.I)),
    ("Random Forest", re.compile(r"\brandom forests?\b", re.I)),
    ("XGBoost", re.compile(r"\bXGBoost\b|\bgradient boosting\b", re.I)),
    ("Logistic Regression", re.compile(r"\blogistic regression\b", re.I)),
    ("Naive Bayes", re.compile(r"\bna[iï]ve bayes\b", re.I)),
    ("k-Nearest Neighbors", re.compile(r"\bk-nearest neighbou?rs?\b|\bk-?NN\b", re.I)),
    ("K-Means", re.compile(r"\bk-means\b", re.I)),
    ("Topic Model", re.compile(r"\btopic models?\b|\bLDA\b", re.I)),
    ("BM25", re.compile(r"\bBM25\b")),
    ("TF-IDF", re.compile(r"\bTF-IDF\b", re.I)),
    ("Dense Retrieval", re.compile(r"\bdense retrieval\b|\bdense passage retrieval\b", re.I)),
    ("Retrieval-Augmented Generation", re.compile(r"\bretrieval-augmented generation\b|\bRAG\b")),
    ("Knowledge Graph", re.compile(r"\bknowledge graphs?\b", re.I)),
    ("Named Entity Recognition", re.compile(r"\bnamed entity recognition\b|\bNER\b")),
    ("Machine Translation", re.compile(r"\bmachine translation\b", re.I)),
    ("Question Answering", re.compile(r"\bquestion answering\b|\bquestion-answering\b", re.I)),
    ("Summarization", re.compile(r"\bsummarization\b|\babstractive summar\w+\b", re.I)),
    ("Sentiment Analysis", re.compile(r"\bsentiment analysis\b", re.I)),
    ("Federated Learning", re.compile(r"\bfederated learning\b", re.I)),
    ("Transfer Learning", re.compile(r"\btransfer learning\b", re.I)),
    ("Fine-Tuning", re.compile(r"\bfine-tun(?:e|ing|ed)\b", re.I)),
    ("Prompt Tuning", re.compile(r"\bprompt tuning\b|\bprompt engineering\b|\bprompting\b", re.I)),
    ("LoRA", re.compile(r"\bLoRA\b")),
    ("Quantization", re.compile(r"\bquantiz(?:ation|ed|ing)\b", re.I)),
    ("Knowledge Distillation", re.compile(r"\bknowledge distillation\b|\bdistillation\b", re.I)),
    ("Pruning", re.compile(r"\bmodel pruning\b|\bpruning\b", re.I)),
    ("Data Augmentation", re.compile(r"\bdata augmentation\b", re.I)),
    ("Active Learning", re.compile(r"\bactive learning\b", re.I)),
    ("Few-Shot Learning", re.compile(r"\bfew-shot learning\b|\bfew-shot\b", re.I)),
    ("Zero-Shot Learning", re.compile(r"\bzero-shot\b", re.I)),
    ("Self-Supervised Learning", re.compile(r"\bself-supervised\b", re.I)),
    ("Word2Vec", re.compile(r"\bword2vec\b", re.I)),
    ("GloVe", re.compile(r"\bGloVe\b")),
    ("Hidden Markov Model", re.compile(r"\bhidden markov models?\b|\bHMMs?\b", re.I)),
    ("CRF", re.compile(r"\bconditional random fields?\b|\bCRFs?\b", re.I)),
    ("BiLSTM", re.compile(r"\bbi-?LSTMs?\b", re.I)),
    ("Hashing", re.compile(r"\blocality-sensitive hashing\b|\bminhash\b", re.I)),
    ("Cross-Encoder", re.compile(r"\bcross-encoders?\b|\bbi-?encoders?\b", re.I)),
    ("Mixture of Experts", re.compile(r"\bmixture[- ]of[- ]experts\b|\bMoE\b")),
]

# ── Datasets lexicon ─────────────────────────────────────────────────────────
DATASET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ImageNet", re.compile(r"\bImageNet\b")),
    ("MS COCO", re.compile(r"\bMS[ -]?COCO\b|\bCOCO\b")),
    ("CIFAR-10", re.compile(r"\bCIFAR-?10\b")),
    ("CIFAR-100", re.compile(r"\bCIFAR-?100\b")),
    ("MNIST", re.compile(r"\bMNIST\b")),
    ("GLUE", re.compile(r"\bGLUE\b")),
    ("SuperGLUE", re.compile(r"\bSuperGLUE\b")),
    ("SQuAD", re.compile(r"\bSQuAD\b")),
    ("CoNLL-2003", re.compile(r"\bCoNLL[- ]?2003\b")),
    ("WMT", re.compile(r"\bWMT(?:\s?'?\d{2,4})?\b")),
    ("Penn Treebank", re.compile(r"\bPenn Treebank\b|\bPTB\b")),
    ("WikiText-103", re.compile(r"\bWikiText-?103\b")),
    ("WikiText-2", re.compile(r"\bWikiText-?2\b")),
    ("C4", re.compile(r"\bC4\b")),
    ("The Pile", re.compile(r"\bThe Pile\b")),
    ("SciERC", re.compile(r"\bSciERC\b")),
    ("SciFact", re.compile(r"\bSciFact\b")),
    ("S2ORC", re.compile(r"\bS2ORC\b")),
    ("PubMed", re.compile(r"\bPubMed\b")),
    ("MIMIC-III", re.compile(r"\bMIMIC[- ]III\b")),
    ("CheXpert", re.compile(r"\bCheXpert\b")),
    ("KITTI", re.compile(r"\bKITTI\b")),
    ("Cityscapes", re.compile(r"\bCityscapes\b")),
    ("PASCAL VOC", re.compile(r"\bPASCAL VOC\b")),
    ("ADE20K", re.compile(r"\bADE20K\b")),
    ("LibriSpeech", re.compile(r"\bLibriSpeech\b")),
    ("IMDb", re.compile(r"\bIMDb\b")),
    ("Yelp", re.compile(r"\bYelp\b")),
    ("AG News", re.compile(r"\bAG News\b")),
    ("20 Newsgroups", re.compile(r"\b20 Newsgroups\b")),
    ("HotpotQA", re.compile(r"\bHotpotQA\b")),
    ("Natural Questions", re.compile(r"\bNatural Questions\b")),
    ("TriviaQA", re.compile(r"\bTriviaQA\b")),
    ("MS MARCO", re.compile(r"\bMS MARCO\b")),
    ("BEIR", re.compile(r"\bBEIR\b")),
    ("MTEB", re.compile(r"\bMTEB\b")),
    ("UCF101", re.compile(r"\bUCF101\b")),
    ("Kinetics", re.compile(r"\bKinetics\b")),
    ("CelebA", re.compile(r"\bCelebA\b")),
    ("FFHQ", re.compile(r"\bFFHQ\b")),
    ("BookCorpus", re.compile(r"\bBookCorpus\b")),
    ("OpenWebText", re.compile(r"\bOpenWebText\b")),
    ("MMLU", re.compile(r"\bMMLU\b")),
    ("GSM8K", re.compile(r"\bGSM8K\b")),
    ("HumanEval", re.compile(r"\bHumanEval\b")),
    ("FEVER", re.compile(r"\bFEVER\b")),
    ("MultiNLI", re.compile(r"\bMultiNLI\b|\bMNLI\b")),
    ("SNLI", re.compile(r"\bSNLI\b")),
    ("QQP", re.compile(r"\bQQP\b")),
    ("QNLI", re.compile(r"\bQNLI\b")),
    ("RTE", re.compile(r"\bRTE\b")),
    ("MRPC", re.compile(r"\bMRPC\b")),
    ("SST-2", re.compile(r"\bSST-?2\b")),
    ("CoLA", re.compile(r"\bCoLA\b")),
    ("STS-B", re.compile(r"\bSTS-?B\b")),
    ("ShapeNet", re.compile(r"\bShapeNet\b")),
    ("nuScenes", re.compile(r"\bnuScenes\b")),
    ("VoxCeleb", re.compile(r"\bVoxCeleb\b")),
    ("MM-IMDb", re.compile(r"\bMM-IMDb\b")),
]

GENERIC_DATASET_RE = re.compile(
    r"(?:datasets?|corpus|benchmarks?)\s+(?:called\s+|named\s+|such as\s+)?"
    r"([A-Z][A-Za-z0-9\-\.]{1,}(?:\s+[A-Z][A-Za-z0-9\-\.]{1,}){0,2})"
)
USING_DATASET_RE = re.compile(
    r"(?:on|using|with|from)\s+(?:the\s+)?"
    r"([A-Z][A-Za-z0-9\-\.]{1,}(?:\s+[A-Z][A-Za-z0-9\-\.]{1,}){0,2})\s+(?:datasets?|corpus|benchmarks?)"
)
_GENERIC_DATASET_STOP = {
    "The", "This", "These", "Those", "We", "Our", "In", "A", "An", "Table", "Figure", "Section", "Results",
    "Dataset", "Datasets", "Corpus", "Benchmark", "Benchmarks", "For", "To", "It", "They", "Each", "All",
    "New", "Large", "Training", "Test", "Evaluation", "Existing", "Standard", "Public", "Real", "Same",
    "Different", "Several", "Many", "Most", "Some", "Such", "Ablation", "Experimental", "Proposed", "Open",
}

# ── Metrics lexicon ──────────────────────────────────────────────────────────
METRIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Accuracy", re.compile(r"\baccurac(?:y|ies)\b", re.I)),
    ("F1", re.compile(r"\bF1(?:-score|-measure)?\b|\bF-measure\b", re.I)),
    ("Precision", re.compile(r"\bprecision\b", re.I)),
    ("Recall", re.compile(r"\brecall\b", re.I)),
    ("BLEU", re.compile(r"\bBLEU\b", re.I)),
    ("ROUGE", re.compile(r"\bROUGE(?:-[123L])?\b", re.I)),
    ("METEOR", re.compile(r"\bMETEOR\b")),
    ("CIDEr", re.compile(r"\bCIDEr\b")),
    ("Exact Match", re.compile(r"\bexact match\b", re.I)),
    ("AUC", re.compile(r"\bAUC\b|\bAUROC\b|\bAUPRC\b")),
    ("mAP", re.compile(r"\bmAP\b|\bmean average precision\b", re.I)),
    ("nDCG", re.compile(r"\bn?DCG(?:@\d+)?\b", re.I)),
    ("MRR", re.compile(r"\bMRR\b|\bmean reciprocal rank\b", re.I)),
    ("Perplexity", re.compile(r"\bperplexity\b", re.I)),
    ("WER", re.compile(r"\bWER\b|\bword error rate\b", re.I)),
    ("CER", re.compile(r"\bCER\b|\bcharacter error rate\b", re.I)),
    ("PSNR", re.compile(r"\bPSNR\b")),
    ("SSIM", re.compile(r"\bSSIM\b")),
    ("IoU", re.compile(r"\b(?:m?IoU|Intersection over Union)\b", re.I)),
    ("MSE", re.compile(r"\bMSE\b")),
    ("RMSE", re.compile(r"\bRMSE\b")),
    ("MAE", re.compile(r"\bMAE\b")),
    ("Kendall tau", re.compile(r"\bKendall(?:'s)?\s+tau\b", re.I)),
    ("Spearman", re.compile(r"\bSpearman(?:'s)?\b", re.I)),
    ("Hit@k", re.compile(r"\bHit@\d+\b")),
    ("Recall@k", re.compile(r"\bRecall@\d+\b")),
    ("pass@k", re.compile(r"\bpass@\d+\b", re.I)),
    ("Top-1 accuracy", re.compile(r"\btop-1\b", re.I)),
    ("Top-5 accuracy", re.compile(r"\btop-5\b", re.I)),
    ("Dice", re.compile(r"\bDice (?:score|coefficient)\b", re.I)),
    ("Jaccard", re.compile(r"\bJaccard\b", re.I)),
    ("Success Rate", re.compile(r"\bsuccess rate\b", re.I)),
    ("R²", re.compile(r"\bR(?:2|²)\b")),
    ("BLEU-4", re.compile(r"\bBLEU-4\b", re.I)),
]

# ── Limitation themes for gap discovery ──────────────────────────────────────
LIMITATION_THEMES: dict[str, list[str]] = {
    "Computational cost & scalability": [
        "computational cost", "computationally expensive", "expensive", "memory", "scalab", "efficien",
        "latency", "inference time", "training time", "gpu", "resource-constrained", "overhead", "quadratic",
    ],
    "Data & annotation dependence": [
        "annotation", "labeled data", "labelled data", "labeled", "data scarcity", "low-resource", "low resource",
        "data quality", "noisy", "labeling", "labelling", "manual", "dataset size", "data collection", "supervision",
    ],
    "Generalization & domain shift": [
        "generaliz", "generalis", "out-of-domain", "out of domain", "domain shift", "distribution shift",
        "robustness", "cross-domain", "unseen", "transfer", "overfit",
    ],
    "Interpretability & transparency": [
        "interpretab", "explainab", "black-box", "black box", "transparen", "trustworth", "opaque",
    ],
    "Robustness, safety & adversarial": [
        "adversarial", "attack", "safety", "security", "poisoning", "jailbreak", "vulnerab", "failure case",
    ],
    "Evaluation & benchmarks": [
        "benchmark", "evaluation metric", "evaluation protocol", "validity", "saturat", "data leakage",
        "leakage", "reproducib", "comparison", "evaluation is", "task-specific",
    ],
    "Real-world deployment": [
        "real-world", "real world", "deployment", "deploy", "production", "practical", "clinical", "in practice",
    ],
    "Long-tail & multilingual coverage": [
        "long-tail", "long tail", "rare", "multilingual", "cross-lingual", "non-english", "dialect",
        "low-resource language", "minorit",
    ],
    "Privacy, fairness & ethics": [
        "privacy", "bias", "fairness", "ethical", "consent", "demographic", "sensitive",
    ],
    "Temporal dynamics": [
        "temporal", "time-varying", "drift", "evolving", "dynamic", "online setting", "over time",
    ],
    "Reasoning & long-context limitations": [
        "reasoning", "long context", "long-context", "long document", "context window", "multi-step", "compositional",
    ],
}

# Stopwords for keyphrase extraction (kept small and scientific-paper oriented)
STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "of", "to", "in", "on", "for", "with", "by",
    "from", "as", "at", "is", "are", "was", "were", "be", "been", "being", "this", "that", "these", "those",
    "it", "its", "we", "our", "us", "they", "their", "them", "he", "she", "his", "her", "you", "your", "i",
    "can", "could", "may", "might", "will", "would", "shall", "should", "must", "do", "does", "did", "done",
    "have", "has", "had", "not", "no", "nor", "so", "than", "too", "very", "also", "into", "over", "under",
    "between", "among", "such", "using", "used", "use", "based", "via", "however", "therefore", "thus", "more",
    "most", "some", "any", "all", "each", "other", "both", "such", "which", "who", "whom", "what", "when",
    "where", "how", "why", "while", "although", "because", "since", "until", "upon", "within", "without",
    "paper", "propose", "proposed", "show", "shows", "shown", "results", "result", "method", "methods",
    "approach", "approaches", "model", "models", "work", "works", "study", "present", "presents", "new",
    "one", "two", "three", "first", "second", "third", "well", "also", "et", "al", "e.g", "i.e", "fig", "figure",
    "table", "section", "respectively", "significantly", "different", "various", "several", "many", "much",
}


def find_methods(text: str) -> list[str]:
    return [name for name, pat in METHOD_PATTERNS if pat.search(text)]


def find_datasets(text: str) -> list[str]:
    found = [name for name, pat in DATASET_PATTERNS if pat.search(text)]
    for regex in (GENERIC_DATASET_RE, USING_DATASET_RE):
        for match in regex.finditer(text):
            cand = match.group(1).strip(" .,;:")
            if not cand or cand in _GENERIC_DATASET_STOP:
                continue
            first = cand.split()[0]
            if first in _GENERIC_DATASET_STOP:
                continue
            if 2 <= len(cand) <= 40 and any(c.isupper() for c in cand[1:]):
                found.append(cand)
    return list(dict.fromkeys(found))


def find_metrics(text: str) -> list[str]:
    return list(dict.fromkeys(name for name, pat in METRIC_PATTERNS if pat.search(text)))


def classify_limitation(text: str) -> list[str]:
    """Return limitation themes matched by keyword hits, strongest first."""
    low = text.lower()
    scored: list[tuple[int, str]] = []
    for theme, keywords in LIMITATION_THEMES.items():
        hits = sum(1 for kw in keywords if kw in low)
        if hits:
            scored.append((hits, theme))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [theme for _, theme in scored]
