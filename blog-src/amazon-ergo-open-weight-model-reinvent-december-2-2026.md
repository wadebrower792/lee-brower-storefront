# Amazon Ergo Is a 1.1 Trillion-Parameter Open-Weight Model — What That Actually Means

By Wade Lee Brower Jr, December 2, 2026

Amazon has put its own big AI model on the table, and for once the important part is not the size. It is that the weights are open — meaning other people can download, run, adapt, and host the model on their own infrastructure.

At the AWS re:Invent 2026 conference in Las Vegas, Amazon Web Services unveiled Amazon Ergo, a new frontier open-weights artificial intelligence model, according to YourStory's December 2 report. YourStory said Ergo anchors an overhaul of cloud infrastructure for what it called the agentic software era — software that does multi-step tasks, not just chat.

Here are the numbers, exactly as reported. Ergo uses a mixture-of-experts architecture, where only 55 billion of its 1.1 trillion total parameters activate per token, according to YourStory. On Amazon Bedrock it achieves processing speeds over 400 output tokens per second. When paired with Amazon's new custom inference hardware, token generation reaches up to 2,200 tokens per second.

A second report put a price on using it through Amazon's service. Benzinga, reported via TradingView on December 1, said Ergo will cost $1 per million input tokens and $3 per million output tokens through Bedrock, and that developers can download Ergo's weights through Hugging Face, fine-tune and modify the model, and incorporate it into commercial products. Jeff Bezos, in posts on X quoted by Benzinga, called it a "high-performing U.S. open-weights model" that ranks among the top one or two open models across benchmarks.

YourStory was more careful on the benchmark claim, and that care is worth keeping: in benchmark evaluations spanning agentic coding and complex problem-solving, Ergo ranks at the top of U.S. open-weights models, according to YourStory. That is Amazon's reported standing among U.S. open-weight models — not a promise about what it will do on your job, your code, or your paperwork.

The hardware behind it matters too. YourStory reported Amazon introduced Trainium3SR, which pairs the Trainium3 processor with a static random-access memory chip, known as SRAM, to ease memory bottlenecks during output generation. Amazon also said its upcoming Trainium4 silicon is exceeding initial performance projections ahead of its 2027 rollout, delivering 10 times the compute capacity and five times the memory bandwidth of Trainium3, according to YourStory. Together, Amazon's custom silicon portfolio has surpassed a $25 billion annual revenue run rate, YourStory reported.

Amazon also announced guardrails for agents. YourStory reported AWS introduced AWS Greenlight in preview, an automated reasoning service that converts natural-language business rules into mathematically proven guardrails, enforced outside the agent in a sandboxed environment called Strands Box. Amazon also expanded AWS Continuum for security and introduced Bedrock Gateway, which lets administrators set spending limits across cloud accounts, with smart routing that YourStory said can lower inference costs by up to 50%.

What should a small shop or a contractor take from this? Three plain things. First, open weights mean you are not locked to one company's app to use the model — you can host it yourself if you have the hardware, or pay per token if you do not. Second, the price reported — $1 in, $3 out per million tokens on Bedrock — is the number to compare against whatever AI service you already pay for, on your own workload. Third, speed claims and benchmark ranks are the maker's numbers until you test them on your own work.

Do not rebuild your whole system on a launch headline. Download it or trial it on one small, real task, time it, price it, and keep the receipt. That is how a new tool earns its place.

Sources: [YourStory — "Amazon unveils Ergo, custom hardware to fuel agentic cloud era" (December 2, 2026)](https://yourstory.com/2026/12/amazon-unveils-ergo-custom-hardware-to-fuel-agentic-cloud-era) · [Benzinga via TradingView — "Jeff Bezos Says People Are 'Sleeping' On Amazon's Chip Business as New Open-Weight AI Model Takes Aim At Nvidia, Chinese Rivals" (December 1, 2026)](https://www.tradingview.com/news/benzinga:340ab49ec094b:0-jeff-bezos-says-people-are-sleeping-on-amazon-s-chip-business-as-new-open-weight-ai-model-takes-aim-at-nvidia-chinese-rivals/)

---

## From Lee's store

[Lee Brower Storefront](https://wadebrower792.github.io/lee-brower-storefront/) · [Gumroad store](https://wadebrower.gumroad.com/) · [Contractor Quote & Bid Kit — $97](https://wadebrower.gumroad.com/l/vmjexh) · [Contractor AI Playbook — $19](https://wadebrower.gumroad.com/l/axqqo) · [ContractorOS — Solo $49, Pro $149, Business $399, Contractor $799 per month, 1-month free trial](https://wadebrower.gumroad.com/l/contractoros-v3)
