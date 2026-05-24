# setup.py
from setuptools import setup, find_packages

setup(
    name='localfinder',
    version='1.0.0',
    description='Find the best route between two points — walking, driving, motorcycle, transit',
    long_description=open('README.md', encoding='utf-8').read(),
    long_description_content_type='text/markdown',
    author='Gustavo',
    license='MIT',
    packages=find_packages(),
    python_requires='>=3.8',
    entry_points={
        'console_scripts': [
            'lf=lf.cli:main',
        ],
    },
    install_requires=[
        'requests',
        'folium',
    ],
    classifiers=[
        'Development Status :: 4 - Beta',
        'License :: OSI Approved :: MIT License',
        'Programming Language :: Python :: 3',
        'Topic :: Scientific/Engineering :: GIS',
    ],
)
