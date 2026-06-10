import os
from werkzeug.utils import secure_filename
import pdfplumber
import docx
import nltk
from nltk.corpus import stopwords
from nltk.tokenize import word_tokenize, sent_tokenize
import heapq
import json
import random
import re

# Initializing NLTK resources needed for summarization
try:
    nltk.data.find('tokenizers/punkt')
    nltk.data.find('corpora/stopwords')
except LookupError:
    nltk.download('punkt')
    nltk.download('punkt_tab')
    nltk.download('stopwords')

ALLOWED_EXTENSIONS = {'txt', 'pdf', 'docx'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def extract_text_from_file(file_path):
    """
    Extracts text from a given file based on its extension.
    Supported extensions: .txt, .pdf, .docx
    """
    _, ext = os.path.splitext(file_path)
    ext = ext.lower()
    
    text = ""
    
    try:
        if ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
                
        elif ext == '.pdf':
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"
                        
        elif ext == '.docx':
            doc = docx.Document(file_path)
            for para in doc.paragraphs:
                text += para.text + "\n"
                
    except Exception as e:
        print(f"Error extracting text from {file_path}: {e}")
        return None
        
    return text.strip()

def generate_summary(text: str, summary_type: str = 'short') -> str:
    """
    A basic extractive summarizer using NLTK word frequencies.
    In a production application, this should be replaced with a HuggingFace Transformer model (e.g., BART, Pegasus).
    """
    from typing import List, Dict, Any, cast

    if not text:
        return ""

    # Basic setup for NLTK extractive summarization
    stop_words = set(stopwords.words("english"))
    words: 'List[str]' = list(word_tokenize(text.lower()))
    
    freq_table: 'Dict[str, int]' = dict()
    for word in words:
        # Cast word to string for type checkers
        word_str: str = str(word)
        if word_str not in stop_words and word_str.isalnum():
            if word_str in freq_table:
                freq_table[word_str] += 1
            else:
                freq_table[word_str] = 1
                
    # Score sentences based on word frequency
    sentences: 'List[str]' = list(sent_tokenize(text))
    sentence_value: 'Dict[str, int]' = dict()
    
    for sentence in sentences:
        sentence_str: str = str(sentence)
        for word, freq in freq_table.items():
            if word in sentence_str.lower():
                # Avoid += on dict to bypass strict pyre check
                val = sentence_value.get(sentence_str, 0)
                sentence_value[sentence_str] = val + freq
                    
    # Determine summary length based on type
    total_sentences = len(sentences)
    
    # Simple heuristic
    if summary_type == 'short':
        num_sentences = max(1, int(total_sentences * 0.15)) # 15% of original length
        num_sentences = min(num_sentences, 5) # cap at 5 sentences
    elif summary_type == 'detailed':
        num_sentences = max(3, int(total_sentences * 0.4)) # 40% of original length
    elif summary_type == 'bullet_points':
        num_sentences = max(2, int(total_sentences * 0.2)) # 20%
    else:
        num_sentences = 3

    # Ensure num_sentences does not exceed total sentences
    num_sentences = min(num_sentences, total_sentences)
    
    # Get top sentences
    if not sentence_value:
        # Fallback for extremely short or weird text
        res = str(text)
        # pyre-ignore[16]
        return res[0:500] + "..." if len(res) > 500 else res

    # pyre-ignore[6]: Incompatible parameter type
    summary_sentences_keys: 'List[str]' = heapq.nlargest(
        num_sentences, 
        list(sentence_value.keys()), 
        key=lambda s: sentence_value.get(s) or 0
    )
    
    # Sort them back into original order
    summary_sentences: 'List[str]' = [str(s) for s in sentences if str(s) in summary_sentences_keys]
    
    if summary_type == 'bullet_points':
        # Format as markdown-style unordered list
        return "\n".join([f"• {s.strip()}" for s in summary_sentences])
    else:
        return " ".join(summary_sentences)

def generate_mindmap(text: str, title: str = "Main Concepts") -> str:
    """
    Generates a professional Mermaid.js mindmap syntax with clusters for a radial feel.
    """
    if not text:
        return "mindmap\n  root((Empty Content))"

    # Clean title
    safe_title = re.sub(r'[^a-zA-Z0-9 ]', '', title)
    if not safe_title:
        safe_title = "Main Concepts"
        
    # Generate summary to extract core concepts rather than noisy full text
    summarized_text = generate_summary(text, summary_type='short')
    if not summarized_text:
        summarized_text = text

    stop_words = set(stopwords.words("english"))
    words = word_tokenize(summarized_text.lower())
    
    freq_table = {}
    for word in words:
        word_str = str(word)
        # Require slightly longer words for mindmap to avoid prepositions/noise
        if word_str not in stop_words and word_str.isalnum() and len(word_str) > 4:
            freq_table[word_str] = freq_table.get(word_str, 0) + 1
            
    # Get top 15 keywords to keep it clean and visually balanced
    top_keywords = heapq.nlargest(15, freq_table.items(), key=lambda x: x[1])
    if not top_keywords:
        return f"mindmap\n  root(({safe_title}))"

    # Create clusters (simple heuristic: 3 or 4 main branches for visual balance)
    branches = {
        "Core Themes": [],
        "Key Insights": [],
        "Detailed Concepts": []
    }
    
    for i, (word, freq) in enumerate(top_keywords):
        target_branch = list(branches.keys())[i % 3]
        branches[target_branch].append(word.title())

    lines = ["mindmap", f"  root(({safe_title}))"]
    
    for branch_name, words in branches.items():
        if not words: continue
        # sanitize branch name - plain text only
        safe_branch = re.sub(r'[^a-zA-Z0-9 ]', '', branch_name)
        lines.append(f"    {safe_branch}({safe_branch})")
        for word in words:
            # Sanitize each word
            safe_word = re.sub(r'[^a-zA-Z0-9 ]', '', word)
            if safe_word:
                # Use square brackets for leaf nodes for visual distinction
                lines.append(f"      {safe_word}[{safe_word}]")
            
    return "\n".join(lines)


def generate_flashcards(text: str, num_cards: int = 5) -> str:
    """
    Generates study flashcards from text.
    Returns string in format:
    Q: ...
    A: ...
    """
    if not text:
        return ""
        
    # Summarize text first for better quality and core ideas
    summarized_text = generate_summary(text, summary_type='detailed')
    if not summarized_text:
        summarized_text = text
        
    stop_words = set(stopwords.words("english"))
    sentences = sent_tokenize(summarized_text)
    
    if len(sentences) < 1:
        return ""
        
    # Filter sentences for ideal flashcard length
    valid_sentences = [s for s in sentences if 30 <= len(s) <= 220]
    if len(valid_sentences) < min(num_cards, 3):
        valid_sentences = sentences
        
    # score sentences to find most important ones globally
    words = word_tokenize(text.lower())
    freq_table = {}
    for word in words:
        if word not in stop_words and word.isalnum():
            freq_table[word] = freq_table.get(word, 0) + 1
            
    sentence_value = {}
    for sentence in valid_sentences:
        s_words = word_tokenize(sentence.lower())
        word_count = len([w for w in s_words if w.isalnum()])
        if word_count == 0:
            continue
            
        score = sum(freq_table.get(w, 0) for w in s_words if w.isalnum() and w not in stop_words)
        
        # Normalize score by word count to reward concise, packed sentences
        sentence_value[sentence] = score / word_count
                
    # Select top sentences for flashcards
    num_cards = min(num_cards, len(valid_sentences))
    top_sentences = heapq.nlargest(num_cards, sentence_value.keys(), key=lambda s: sentence_value.get(s, 0))
    
    flashcards = []
    for sentence in top_sentences:
        # Find the most frequent keyword in this sentence to form a question
        s_words = word_tokenize(sentence.lower())
        keywords = [w for w in s_words if w in freq_table and w.isalnum() and len(w) > 3]
        if not keywords:
            continue
            
        best_keyword = max(keywords, key=lambda w: freq_table.get(w, 0))
        
        # simple heuristic for Q & A
        q = f"What is the key concept or definition of '{best_keyword.title()}'?"
        a = sentence.strip()
        
        flashcards.append(f"Q: {q}\nA: {a}")
        
    if not flashcards:
        return "Q: What is the main topic?\nA: Summarization was unable to extract specific flashcards."
        
    return "\n\n".join(flashcards)


def generate_quiz(text: str, num_questions: int = 5) -> str:
    """
    Generates a multiple-choice quiz from text.
    Returns a JSON string of questions.
    """
    if not text:
        return "[]"
        
    stop_words = set(stopwords.words("english"))
    sentences = sent_tokenize(text)
    
    if len(sentences) < 1:
        return "[]"
        
    words = word_tokenize(text.lower())
    freq_table = {}
    for word in words:
        if word not in stop_words and word.isalnum():
            freq_table[word] = freq_table.get(word, 0) + 1
            
    sentence_value = {}
    for sentence in sentences:
        for word, freq in freq_table.items():
            if word in sentence.lower():
                sentence_value[sentence] = sentence_value.get(sentence, 0) + freq
                
    num_questions = min(num_questions, len(sentences))
    top_sentences = heapq.nlargest(num_questions, list(sentence_value.keys()), key=lambda s: sentence_value.get(s, 0))
    
    # Get all potential keywords for distractors
    all_keywords = [w for w, f in sorted(freq_table.items(), key=lambda x: x[1], reverse=True) if w.isalnum()]
    
    quiz_data = []
    for sentence in top_sentences:
        s_words = word_tokenize(sentence.lower())
        keywords = [w for w in s_words if w in freq_table and w.isalnum()]
        if not keywords:
            continue
            
        best_keyword = max(keywords, key=lambda w: freq_table.get(w, 0))
        
        # Blank out the word in the sentence
        question_text = re.sub(rf"(?i)\b{best_keyword}\b", "_____", sentence, count=1)
        
        # Generate distractors
        distractors = [w for w in all_keywords if w.lower() != best_keyword.lower()]
        
        # Ensure we have enough distractors, else use generic ones
        while len(distractors) < 3:
            distractors.append(f"Option {len(distractors)}")
            
        options = random.sample(distractors[:15], 3)
        options.append(best_keyword)
        random.shuffle(options)
        
        correct_idx = options.index(best_keyword)
        
        quiz_data.append({
            "question": f"Fill in the blank: {question_text}",
            "options": options,
            "answer": correct_idx
        })
        
    return json.dumps(quiz_data)

