---
title: "7. Attention is all about Matrices"
date: 2026-12-27
description: "Attention is all about Matrices"
draft: false
menu:
  sidebar:
    name: "7. Attention is all about Matrices"
    identifier: attention-is-all-about-matrices
    parent: linalg
    weight: 15
tags: []
categories: []
images: ["hero.png"]
---

## Introduction

In 1850, the English mathematician James Joseph Sylvester, studying rectangular arrays of numbers, came to see such an array as the parent of several smaller square arrays. He coined the word matrix for it in the Philosophical Magazine. Matrix comes from Latin and means "womb"; Sylvester used it for a grid that gives birth to determinants. Determinants had existed for more than 150 years before the word was coined, invented by mathematicians as algebraic formulas for solving systems of linear equations and eliminating variables detailed in part 2 of this blog series.

Some 170 years later, a new intelligence, the now-ubiquitous Artificial Intelligence powered by large language models, was born from the same womb. Fittingly, all intelligence, human or artificial, begins in a womb. In his seminal 2015 book The Master Algorithm, Pedro Domingos noted that some deep learning researchers claimed backpropagation, the algorithm that trains neural networks, is the Master Algorithm and needs only more scaling i.e., more data and compute. In a recent interview, the author acknowledged that the Transformer is the closest thing to a master algorithm we have so far.[^1] He still maintains that the true Master Algorithm will unify the five tribes of machine learning: Symbolists, who learn by inverse deduction; Connectionists, who learn by backpropagation and architects of today's AI; Bayesians, who learn by probabilistic inference; Evolutionaries, who simulate natural selection; and Analogizers, who learn by recognizing similarity. That algorithm, he argues, could open the door to artificial general intelligence.

What brings the Transformer closest to a Master Algorithm is the self-attention mechanism at the heart of the landmark 2017 paper "Attention Is All You Need." Beneath its matrix multiplications, attention compares each token with every other token by dot-product similarity, which is the Analogizers' core idea. Its scaled softmax turns those scores into a normalized probability distribution, much as Bayes' theorem turns likelihoods and priors into a posterior. The whole system is trained by the Connectionists' backpropagation, and reinforcement learning from human feedback adds a further step, generalizing from examples of human preference. Seen this way, today's Transformers already blend several tribes, and the vision of a unifying Master Algorithm comes into focus.

If Sylvester named the womb, his friend Arthur Cayley gave it its algebra. In 1858, eight years after the word was coined, Cayley defined matrix multiplication as the composition of linear transformations, the very operation on which attention, and the whole Transformer, runs.

## Query, Key and Value Matrices in Attention
At the core of the attention mechanism in LLMs are three matrices: Query, Key, and Value. These matrices are how transformers actually pay attention to different parts of the input. 

<video src='/mysite/public/files/linalg/ATT_TransformerZoom.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

*From the Transformer to Multi-Head Attention to Scaled Dot-Product (self-)Attention. Diagram adapted from Vaswani et al., ["Attention Is All You Need"](https://arxiv.org/abs/1706.03762) (2017).*

The video ends on the formula the paper gives for scaled dot-product attention:

$$\mathrm{Attention}(Q, K, V) = \mathrm{softmax}\left(\frac{QK^{\mathsf T}}{\sqrt{d_k}}\right)V$$

Read from the inside out, it is the self-attention block of the video from the bottom up:

- $Q$, $K$ and $V$ are the query, key and value matrices, with one row per word.
- $QK^{\mathsf T}$, the first **MatMul**, scores every query against every key: entry $(i, j)$ is the dot product $\vec q_i \cdot \vec k_j$.
- Dividing by $\sqrt{d_k}$ is the **Scale** block, where $d_k$ is the length of each query and key vector.
- **Mask (opt.)** isn't written in the formula: a decoder sets the scores of words that come later to $-\infty$ before the softmax.
- **SoftMax** turns each row of scores into weights that are positive and add up to 1.
- Multiplying by $V$, the second **MatMul**, mixes the values in proportion to those weights.

The Multi-Head Attention block runs $h$ of these side by side, each head with its own learned projection matrices, then joins the heads and mixes them with one more matrix, $W^O$:

$$\mathrm{head}\_i = \mathrm{Attention}(QW_i^Q,\ KW_i^K,\ VW_i^V)$$

$$\mathrm{MultiHead}(Q, K, V) = \mathrm{Concat}(\mathrm{head}\_1, \dots, \mathrm{head}\_h)\\,W^O$$

The original Transformer uses $h = 8$ heads on 512-dimensional word vectors, so each head works with $d_k = 512/8 = 64$. In **self**-attention all three inputs are the same matrix of word vectors, $X$, so a head's queries, keys and values are $XW_i^Q$, $XW_i^K$ and $XW_i^V$. That is the notation in the rest of this post, which follows a single head: $Q = XW^Q$, $K = XW^K$ and $V = XW^V$.

## Intuition for Key, Query and Value matrices

Where do these three roles come from, and why do they make sense? An everyday analogy helps.

Suppose you want to learn more about fruit flies in an entomology reference book you found in your local library. You don’t start reading the book from the first page. Instead, you turn to the index at the back, scan its entries until one matches your question, and follow the page number to the content you are seeking. Three things are at work: the question you have in mind, *tell me more about fruit flies* (the **query**), the entries that say what each page is about (the **keys**), and the pages themselves, which give back the content (the **values**).

Attention does the same thing, with two differences. First, everything is a vector, and "how well does this entry match my question" is a dot product, $q \cdot k$: large when the two point the same way, small or negative when they don't. Second, attention never picks a single entry. Softmax turns the match scores into weights that add up to 1, and attention reads **every** page, each in proportion to its weight. A book index is a hard lookup; attention is a soft one. That softness is what makes it trainable: a hard choice of one entry has no slope to follow, but a weighted blend changes smoothly as the weights change, so backpropagation can adjust it.

<video src='/mysite/public/files/linalg/ATT_BookIndex.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

In the video, the book's index has an exact match, *fruit fly*, which points to page 112: tiny flies that breed in ripening fruit. Attention scores every entry against the question instead. *Fruit fly* gets 71% of the weight, *fruit pests* 17%, *house fly* 6%, *crane fly* 4% and *mayfly* 2%, so the answer is mostly page 112 with a little about fruit pests mixed in:

$$\vec z = \sum_j a_j\\,\vec v_j = 0.71\\,\vec v_{112} + 0.17\\,\vec v_{140} + 0.06\\,\vec v_{104} + 0.04\\,\vec v_{88} + 0.02\\,\vec v_{63}$$

Each $a_j$ is a softmax weight and each $\vec v_j$ is what page $j$ says. These weights are made up for the illustration; in a real model they come from the dot products of learned queries and keys, as the worked example below shows.

In **self**-attention, every word in a sentence plays all three roles at once. It asks its own question (its query), lists itself in the index (its key), and offers its meaning (its value). The three roles come from three learned matrices, $W^Q$, $W^K$ and $W^V$, applied to the same word vector.

### Time flies like an arrow; fruit flies like a banana

In the 1960s, Harvard’s Anthony Oettinger used "Time flies like an arrow" and "Fruit flies like a banana" to illustrate how many grammatical readings a computer parser can find in sentences that humans understand effortlessly.[^3] Originating in his computational linguistics research, the pair serves as a classic test of reading in context: in the first clause, flies is a verb and like means "in the manner of," whereas in the second, fruit flies is a compound noun naming the insects and like is the verb meaning "enjoy."

A word embedding gives every word a single vector, so both *flies* start out **identical**, and so do both *like*s. Whatever tells them apart has to come from the words around them. Self-attention is the step that brings it in.

A trained model is hard to read: GPT-2, the small one, has 768-dimensional word vectors, 12 heads in each of its 12 layers, and 64 dimensions per head, all learned from data. So instead I built **one attention head by hand**, with 6-dimensional word vectors and numbers chosen so that every step can be checked with pencil and paper. The operations are the ones in the block we zoomed into, in the same order. Hand-built doesn't mean fanciful: interpretability researchers find heads in trained models that do what this one does, attending to the previous token.[^2] The video steps through every operation; the sections below follow it.

<video src='/mysite/public/files/linalg/ATT_SelfAttentionSteps.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

#### Step 1: word embeddings

Dropping the semicolon leaves ten tokens, numbered 0 to 9. Each token will become a vector in a **six-dimensional** space ($d_{\text{model}} = 6$), and we decide up front what its six axes are for: the **first four hold the word's meaning** and the **last two hold its position** in the sentence. The word's embedding fills only the first four axes, and its positional encoding only the last two. So when we add them below, no dimensions are added: each fills in the axes the other leaves at zero.

A real Transformer reserves no axes. In the original paper, the embedding and the positional encoding are both dense 512-dimensional vectors added coordinate by coordinate, so meaning and position share the same 512 numbers and training learns to tell them apart. Our toy keeps them on separate axes only so that every number is easy to read.

The four meaning axes measure how much a word is a noun, a verb, a function word (*an*, *a*, the preposition *like*), and a living thing or food:

| word | noun | verb | function | living |
|---|---|---|---|---|
| Time, arrow | 1 | 0 | 0 | 0 |
| flies | 0.5 | 0.5 | 0 | 0.5 |
| like | 0 | 0.5 | 0.5 | 0 |
| an, a | 0 | 0 | 1 | 0 |
| fruit, banana | 1 | 0 | 0 | 1 |

*Flies* is half noun, half verb and half living thing, because on its own we can't tell which it is.

#### Step 2: positional encoding

The embedding knows nothing about order, so the Transformer adds a **positional encoding**. The original paper uses sines and cosines at many frequencies; we use a single pair on the two position axes, turning 36° per position. As a six-dimensional vector, the positional encoding of token $i$ is

$$\vec p_i = (0,\ 0,\ 0,\ 0,\ \cos 36^\circ i,\ \sin 36^\circ i)$$

so the first *flies*, token 1, gets $\vec p_1 = (0,\ 0,\ 0,\ 0,\ 0.81,\ 0.59)$.

Stacking one row per token, in sentence order, turns these into two matrices with ten rows and six columns:

- The **embedding matrix** $E$: row $i$ holds the four features of token $i$ from the table above, followed by two zeros. Our vocabulary is just the **eight distinct words** of the sentence, and the features are written by hand: *flies* and *like* each appear twice but have one row in the table, so both copies get the same features. A trained model learns its embedding along with everything else, over a vocabulary of tens of thousands of subword tokens, and looks up one row for each token: GPT-2's embedding matrix is $50{,}257 \times 768$.
- The **positional encoding matrix** $P$: row $i$ is $\vec p_i$, zero in the first four columns and $(\cos 36^\circ i,\ \sin 36^\circ i)$ in the last two.

Each matrix is zero wherever the other has values, so adding them, $X = E + P$, simply writes the two side by side. Here is $X$, with the embedding in the first four columns and the position in the last two:

| # | word | noun | verb | function | living | cos | sin |
|---|---|---|---|---|---|---|---|
| 0 | Time | 1 | 0 | 0 | 0 | 1 | 0 |
| **1** | **flies** | **0.5** | **0.5** | **0** | **0.5** | **0.81** | **0.59** |
| 2 | like | 0 | 0.5 | 0.5 | 0 | 0.31 | 0.95 |
| 3 | an | 0 | 0 | 1 | 0 | −0.31 | 0.95 |
| 4 | arrow | 1 | 0 | 0 | 0 | −0.81 | 0.59 |
| 5 | fruit | 1 | 0 | 0 | 1 | −1 | 0 |
| **6** | **flies** | **0.5** | **0.5** | **0** | **0.5** | **−0.81** | **−0.59** |
| 7 | like | 0 | 0.5 | 0.5 | 0 | −0.31 | −0.95 |
| 8 | a | 0 | 0 | 1 | 0 | 0.31 | −0.95 |
| 9 | banana | 1 | 0 | 0 | 1 | 0.81 | −0.59 |

The rows, and the subscripts that name them, are numbered from 0, starting with *Time*. So $\vec x_1$ is the **second** row of $X$, the first *flies*, and $\vec x_6$ is the **seventh** row, the second *flies*:

$$\vec x_1 = (0.5,\ 0.5,\ 0,\ 0.5,\ 0.81,\ 0.59), \qquad \vec x_6 = (0.5,\ 0.5,\ 0,\ 0.5,\ -0.81,\ -0.59)$$

They are the same word in different places: the first four numbers match, and only the last two, the position, differ. Position is the **only** thing that tells them apart.

#### Step 3: where the three matrices come from

Each word's vector $\vec x_i$ is multiplied by three matrices, one for each role, to give the word its query, key and value:

$$\vec q_i = \vec x_i W^Q, \qquad \vec k_i = \vec x_i W^K, \qquad \vec v_i = \vec x_i W^V$$

So where do $W^Q$, $W^K$ and $W^V$ come from? They are **parameters** of the model, learned the same way as the weights of any neural network layer. Before training, every entry is a small random number. Training then shows the model an enormous amount of text and asks it, again and again, to predict the next word. Each wrong prediction produces an error, and backpropagation works out how much every entry of every matrix contributed to that error and nudges each one in the direction that would have made the prediction better. Repeated over billions of words, the nudges settle into matrices whose queries and keys match when one word is useful context for another. Once training ends, the matrices are frozen: they don't change from sentence to sentence, and the same $W^Q$, $W^K$ and $W^V$ multiply every word in every sentence. Every head in every layer has its own three.

Their shape comes from the vectors they connect. Each word vector has 6 features and each query, key and value has $d_k = 3$ dimensions, so each matrix is $6 \times 3$. (In the original Transformer they are $512 \times 64$.) Stacking the ten word vectors as the rows of $X$ projects all ten words at once:

$$\underbrace{Q}\_{10 \times 3} = \underbrace{X}\_{10 \times 6}\\,\underbrace{W^Q}\_{6 \times 3}, \qquad K = XW^K, \qquad V = XW^V$$

<video src='/mysite/public/files/linalg/ATT_QKVProjection.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

#### Step 4: queries, keys and values

A trained model would find its own numbers. For this example I set them by hand, to values of the kind a trained head can learn, so that you can see what each one does. Their rows follow the six features of $X$ (noun, verb, function, living, cos, sin):

$$W^Q = \begin{bmatrix} 0 & 0 & 0 \\\\ 0 & 0 & 3 \\\\ 0 & 0 & 0 \\\\ 0 & 0 & 0 \\\\ 8.1 & -5.9 & 0 \\\\ 5.9 & 8.1 & 0 \end{bmatrix}, \quad W^K = \begin{bmatrix} 0 & 0 & 2 \\\\ 0 & 0 & 0 \\\\ 0 & 0 & 0 \\\\ 0 & 0 & 0 \\\\ 1 & 0 & 0 \\\\ 0 & 1 & 0 \end{bmatrix}, \quad W^V = \begin{bmatrix} 1 & 0 & 0 \\\\ 0 & 1 & 0 \\\\ 0 & 0 & 0 \\\\ 0 & 0 & 1 \\\\ 0 & 0 & 0 \\\\ 0 & 0 & 0 \end{bmatrix}$$

The block of $W^Q$ that acts on the position is a rotation matrix, the kind that turned the unit square in the [first post of this series]({{< relref "posts/Math Foundations for AI/Linear Algebra/Matrices/index.md" >}}), scaled by 10:

$$\begin{bmatrix} 8.1 & -5.9 \\\\ 5.9 & 8.1 \end{bmatrix} = 10 \begin{bmatrix} \cos 36^\circ & -\sin 36^\circ \\\\ \sin 36^\circ & \cos 36^\circ \end{bmatrix}$$

A row vector multiplied by it turns **back** by 36°, so a word at position $i$ gets a query that points at position $i - 1$: *what is the word right before me?* The 3 in the *verb* row adds a second question for verb-like words: *and is it a noun?* $W^K$ is the index entry: it passes the position through unchanged and marks nouns with a 2. $W^V$ hands on what a word means: its noun, verb and living features.

**Why some rows are zero.** Each matrix maps a word's six features down to three numbers, so each has to leave something out, and a row of zeros is how it ignores a feature. $W^Q$ uses only the *verb* row and the position; $W^K$ only *noun* and the position; $W^V$ keeps *noun*, *verb* and *living*, and drops *function* and the position. Because $W^V$ drops *function*, the words *an* and *a* pass on the value $(0,\ 0,\ 0)$. That is why *arrow*, whose largest weight goes to *an*, ends up with a faint output in Step 9.

Keeping three of six features is a low-rank projection, like the truncated SVD of the [previous post]({{< relref "posts/Math Foundations for AI/Linear Algebra/Eigenvalues Eigenvectors and SVD/index.md" >}}): each matrix has rank at most 3. But *noun*, *verb* and *living* are not the **principal components** of our word vectors. PCA keeps the directions along which the data varies most, and for our words those turn out to be mixtures of the features. An attention head keeps the directions that help with its job, and training decides which those are: a head that looked for articles would keep the *function* row this one ignores.

For the second *flies*, $\vec x_6 = (0.5,\ 0.5,\ 0,\ 0.5,\ -0.81,\ -0.59)$:

$$\begin{aligned} q_1 &= (-0.81)(8.1) + (-0.59)(5.9) = -10.04 \\\\ q_2 &= (-0.81)(-5.9) + (-0.59)(8.1) = 0 \\\\ q_3 &= (0.5)(3) = 1.5 \end{aligned}$$

Up to rounding, that is $10\\,\vec p_5 = (-10,\ 0)$, the position of *fruit*, plus the noun question. All ten rows:

| # | word | query $\vec q$ | key $\vec k$ | value $\vec v$ |
|---|---|---|---|---|
| 0 | Time | (8.1, −5.9, 0) | (1, 0, 2) | (1, 0, 0) |
| 1 | flies | (10.04, 0, 1.5) | (0.81, 0.59, 1) | (0.5, 0.5, 0.5) |
| 2 | like | (8.12, 5.87, 1.5) | (0.31, 0.95, 0) | (0, 0.5, 0) |
| 3 | an | (3.09, 9.52, 0) | (−0.31, 0.95, 0) | (0, 0, 0) |
| 4 | arrow | (−3.08, 9.56, 0) | (−0.81, 0.59, 2) | (1, 0, 0) |
| 5 | fruit | (−8.1, 5.9, 0) | (−1, 0, 2) | (1, 0, 1) |
| 6 | flies | (−10.04, 0, 1.5) | (−0.81, −0.59, 1) | (0.5, 0.5, 0.5) |
| 7 | like | (−8.12, −5.87, 1.5) | (−0.31, −0.95, 0) | (0, 0.5, 0) |
| 8 | a | (−3.09, −9.52, 0) | (0.31, −0.95, 0) | (0, 0, 0) |
| 9 | banana | (3.08, −9.56, 0) | (0.81, −0.59, 2) | (1, 0, 1) |

The two *flies* now have queries pointing in opposite directions, each at its own previous word, but their values are still identical.

#### Step 5: MatMul, every query meets every key

The first MatMul compares every query with every key at once:

$$S = QK^{\mathsf T}, \qquad s_{ij} = \vec q_i \cdot \vec k_j$$

$S$ is a 10×10 table of match scores, one row per word asking and one column per word being asked. For the second *flies* and *fruit*:

$$\vec q_6 \cdot \vec k_5 = (-10.04)(-1) + (0)(0) + (1.5)(2) = 13.04$$

and for the first *flies* and *Time*, $\vec q_1 \cdot \vec k_0 = (10.04)(1) + (0)(0) + (1.5)(2) = 13.04$. It is the same score, because both queries find a noun exactly one word back: 10.04 for the position and 3 for the noun. The rest of the second *flies*'s row falls off with distance: 11.13 for *arrow* (two back, also a noun) and 9.63 for itself.

#### Step 6: Scale

Next, every score is divided by $\sqrt{d_k}$, the square root of the query and key length, here $\sqrt 3 \approx 1.73$, so 13.04 becomes 7.53. The dot product of two long vectors adds up many terms and grows with their length; without the scaling, the softmax in Step 8 would push almost all the weight onto one word and leave almost no gradient to learn from. Vaswani et al. give this as the reason for the scaling.

#### Step 7: Mask (optional)

GPT and the other large language models are **decoders**: they write one word at a time, so a word may only look at itself and the words before it. The mask sets every score above the diagonal ($j > i$) to $-\infty$. This is called a **causal mask**: a word may be influenced only by the words before it, never by later ones, just as a model writing text can only predict the next word from the words so far. An encoder, such as the left tower of the Transformer in the video above, or BERT, skips this step and lets every word see the whole sentence. We use the mask: the first *flies* can see only *Time* and itself.

#### Step 8: SoftMax

Softmax turns each row of scores into weights that are positive and add up to 1:

$$a_{ij} = \frac{e^{s_{ij}}}{\sum_k e^{s_{ik}}}$$

Since $e^{-\infty} = 0$, masked words get no weight. For the second *flies*, the scaled scores of the words it can see are −4.07 (Time), −3.83 (flies), −1.80 (like), 1.80 (an), 6.43 (arrow), **7.53 (fruit)** and 5.56 (itself). Exponentiating gives about 0.02, 0.02, 0.2, 6, 619, 1863 and 260, which add up to 2748, so

$$a_{6,\text{arrow}} = \frac{619}{2748} = 0.23, \qquad a_{6,\text{fruit}} = \frac{1863}{2748} = 0.68, \qquad a_{6,\text{flies}} = \frac{260}{2748} = 0.09$$

For the first *flies*, only *Time* (7.53) and itself (5.56) are visible: $a_{1,\text{Time}} = \frac{1}{1 + e^{-1.97}} = 0.88$.

Notice what softmax does with the low scores. A negative score never gives a zero weight, because $e^{s} > 0$ for every real $s$. What matters is how far a score falls below the largest in its row. *Time* scores 11.6 below *fruit*, so its weight is $e^{-11.6} \approx 0.00001$ times *fruit*'s, about 0.000006. Even *an*, whose score of 1.80 is positive, gets only 0.002, because it is 5.7 below the top. Each point of score multiplies a weight by $e \approx 2.7$, so a gap of a few points makes a weight vanishingly small, but never zero. Only the masked words, scored $-\infty$, get exactly 0. The video marks the difference: masked entries show 0 and tiny ones show $\approx 0$.

The whole attention matrix $A$, with blanks for weights below 0.005, whether masked or merely tiny:

| | Time | flies | like | an | arrow | fruit | flies | like | a | banana |
|---|---|---|---|---|---|---|---|---|---|---|
| **Time** | 1.00 | | | | | | | | | |
| **flies** | **0.88** | 0.12 | | | | | | | | |
| **like** | 0.41 | 0.52 | 0.07 | | | | | | | |
| **an** | 0.01 | 0.20 | 0.59 | 0.20 | | | | | | |
| **arrow** | | 0.01 | 0.20 | 0.59 | 0.20 | | | | | |
| **fruit** | | | 0.01 | 0.20 | 0.60 | 0.19 | | | | |
| **flies** | | | | | 0.23 | **0.68** | 0.09 | | | |
| **like** | | | | | 0.02 | 0.40 | 0.51 | 0.07 | | |
| **a** | | | | | | 0.01 | 0.20 | 0.59 | 0.20 | |
| **banana** | 0.01 | | | | | | 0.01 | 0.19 | 0.59 | 0.20 |

Each row is one word's answer to its query: how much of every other word to read. The bright diagonal just below the main one is the *previous word* pattern.

#### Step 9: MatMul with the values

The last MatMul reads the values, each in proportion to its weight:

$$Z = AV, \qquad \vec z_i = \sum_j a_{ij}\\,\vec v_j$$

$$\vec z_{\text{flies},1} = 0.88\\,\vec v_{\text{Time}} + 0.12\\,\vec v_{\text{flies}} = (0.94,\ 0.06,\ 0.06)$$

$$\vec z_{\text{flies},2} = 0.23\\,\vec v_{\text{arrow}} + 0.68\\,\vec v_{\text{fruit}} + 0.09\\,\vec v_{\text{flies}} = (0.95,\ 0.05,\ 0.73)$$

### Same word in, different meaning out

Both *flies* went in with a *living thing* feature of 0.5 and come out at **0.06** and **0.73**. The graph shows why. It steps through the sentence word by word, with an arrow from each word to every word it reads, labelled with its attention weight:

<video src='/mysite/public/files/linalg/ATT_WhoAttendsWhom.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

Almost every word's strongest arrow points one word back. For the first *flies* that word is *Time*, an abstract noun, so it picks up nothing alive; the second *flies* reads *fruit* and comes away as an insect. The same head splits the two *like*s too (0.26 and 0.65), though finishing that job takes more heads and layers. In a full Transformer, $Z$ is multiplied by $W^O$ and added back to $X$, so each word keeps its own meaning and gains its context.

### At inference time: one word at a time, and the KV cache

Everything above computed all ten rows at once, as in training, where the whole sentence is known. When it generates text, a model writes one token at a time. On reaching *banana*, it needs only one new row:

$$\vec q_9 = \vec x_9 W^Q, \qquad \vec k_9 = \vec x_9 W^K, \qquad \vec v_9 = \vec x_9 W^V$$

$$\vec z_9 = \mathrm{softmax}\left(\frac{\vec q_9\\,K^{\mathsf T}}{\sqrt{d_k}}\right)V$$

That is one row of scores with nothing to mask, and it gives exactly the last row of our attention table.

Thanks to the causal mask, the keys and values of earlier tokens never change, so the model keeps them in a **KV cache** and appends one row per new token. Queries are used only once and aren't cached. Each step then costs one query against the cached keys, instead of redoing the work for every earlier token. The price is memory: for GPT-2 small, $2 \times 12 \times 768 = 18{,}432$ numbers, about 37 KB per token, or 38 MB for a 1,024-token context, and many gigabytes for today's long-context models. Inference therefore runs in two phases: a **prefill** that processes the prompt at once and fills the cache, then a **decode** that generates one token at a time.

### Attention is all about matrices

Apart from one softmax, every step in this post was a matrix transformation: words became the rows of $X$, three learned matrices turned them into queries, keys and values, $QK^{\mathsf T}$ scored every pair, and $AV$ weighted the values. Three of Domingos' tribes meet in those few lines: the dot product measures similarity, as the Analogizers do; the softmax turns scores into a distribution, much like a Bayesian posterior; and the matrices are learned by the Connectionists' backpropagation.

---

[^1]: Pedro Domingos, interview with "Eye On AI", at 34:50. https://youtu.be/X9x1BBO8O0k?si=hwy82m7p9VjOVOCQ&t=2090

[^2]: Catherine Olsson et al., "In-context Learning and Induction Heads", Anthropic, 2022. Trained models contain *previous-token heads*, which attend to the word just before. https://transformer-circuits.pub/2022/in-context-learning-and-induction-heads/index.html

[^3]: Anthony G. Oettinger, "The Uses of Computers in Science", Scientific American, Vol. 215, No. 3, September 1966, p. 160 (quote on p. 168). The history of the saying is traced by Quote Investigator: https://quoteinvestigator.com/2010/05/04/time-flies/
