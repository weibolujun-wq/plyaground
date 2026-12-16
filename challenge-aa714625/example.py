"""Synthetic interface demonstration only."""
def make_figure():
    import matplotlib.pyplot as plt
    f,ax=plt.subplots(figsize=(4,3))
    ax.plot([1,2,3],[2,5,3],color='#126575',lw=1.4,marker='o')
    ax.set(xlabel='Time (s)',ylabel='Signal (mV)',title='Detector A')
    return f
