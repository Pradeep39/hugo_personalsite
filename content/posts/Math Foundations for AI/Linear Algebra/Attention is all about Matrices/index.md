---
title: "7. Attention is all about Matrices"
date: 2026-12-13
description: "Attention is all about Matrices"
draft: true
menu:
  sidebar:
    name: "7. Attention is all about Matrices"
    identifier: attention-is-all-about-matrices
    parent: linalg
    weight: 15
tags: []
categories: []
---

## Introduction

In 1850, the English mathematician James Joseph Sylvester, studying rectangular arrays of numbers, came to see such an array as the parent of several smaller square arrays. He coined the word matrix for it in the Philosophical Magazine. Matrix comes from Latin and means "womb"; Sylvester used it for a grid that gives birth to determinants. Determinants had existed for more than 150 years before the word was coined, invented by mathematicians as algebraic formulas for solving systems of linear equations and eliminating variables detailed in part 2 of this blog series.

Some 170 years later, a new intelligence, the now-ubiquitous Artificial Intelligence powered by large language models, was born from the same womb. Fittingly, all intelligence, human or artificial, begins in a womb. In his seminal 2015 book The Master Algorithm, Pedro Domingos noted that some deep learning researchers claimed backpropagation, the algorithm that trains neural networks, is the Master Algorithm and needs only more data and compute. In a recent interview, the author acknowledged that the Transformer is the closest thing to a master algorithm we have so far.[^1] He still maintains that the true Master Algorithm will unify the five tribes of machine learning: Symbolists, who learn by inverse deduction; Connectionists, who learn by backpropagation and built today's AI; Bayesians, who learn by probabilistic inference; Evolutionaries, who simulate natural selection; and Analogizers, who learn by recognizing similarity. That algorithm, he argues, could open the door to artificial general intelligence.

What brings the Transformer closest to a Master Algorithm is the self-attention mechanism at the heart of the landmark 2017 paper "Attention Is All You Need." Beneath its matrix multiplications, attention compares each token with every other token by dot-product similarity, which is the Analogizers' core idea. Its scaled softmax turns those scores into a normalized probability distribution, much as Bayes' theorem turns likelihoods and priors into a posterior. The whole system is trained by the Connectionists' backpropagation, and reinforcement learning from human feedback adds a further step, generalizing from examples of human preference. Seen this way, today's Transformers already blend several tribes, and the vision of a unifying Master Algorithm comes into focus.

If Sylvester named the womb, his friend Arthur Cayley gave it its algebra. In 1858, eight years after the word was coined, Cayley defined matrix multiplication as the composition of linear transformations, the very operation on which attention, and the whole Transformer, runs. In that sense, _**attention is all about matrices**_.

## Query, Key and Value Matrices in Attention
At the core of the attention mechanism in LLMs are three matrices: Query, Key, and Value. These matrices are how transformers actually pay attention to different parts of the input. 

<video src='/mysite/public/files/linalg/ATT_TransformerZoom.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

*From the Transformer to Multi-Head Attention to Scaled Dot-Product (self-)Attention. Diagram adapted from Vaswani et al., ["Attention Is All You Need"](https://arxiv.org/abs/1706.03762) (2017). The Manim source for this animation is archived in a [Jupyter notebook](/mysite/public/files/linalg/attention_zoom.ipynb).*


[^1]: Pedro Domingos, interview with "Eye On AI", at 34:50. https://youtu.be/X9x1BBO8O0k?si=hwy82m7p9VjOVOCQ&t=2090